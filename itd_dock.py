"""
ITD DOCK — Motor de docking FFT + GPU para aptameros RNA vs enzima.
Version adaptada para integracion con la interfaz grafica.

Dependencias: torch, biopython, scipy, numpy, pandas
"""

import os
import gc

from amber_params import (
    get_vdw_params, get_partial_charge,
    HBOND_DONORS, HBOND_ACCEPTORS, HBOND_DISTANCE_MAX,
)

# =============================================================================
# CONFIGURACION
# =============================================================================
GRID_SIZE        = 96
FFT_SIZE         = 192
SPACING          = 0.8
ROTATION_STEP    = 20
BATCH_SIZE       = 12
SIGMA_SMOOTH     = 1.0
TOP_K_CANDIDATES = 50
OPT_STEPS        = 150

WEIGHT_ENERGY    = 1.0
WEIGHT_STABILITY = 0.3
WEIGHT_G4        = 0.2

# Nombre del CSV de checkpoint dentro de output_dir
CSV_RANKING = "ranking_incremental.csv"


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================

def _parse_secondary_structure(struct_str):
    import re
    paired   = struct_str.count('(') + struct_str.count(')')
    unpaired = struct_str.count('.')
    total    = len(struct_str)
    hairpins    = len(re.findall(r'\(+\.+\)+', struct_str))
    flexibility = unpaired / total if total > 0 else 0.5
    return {
        'paired_bases': paired,
        'hairpins':     hairpins,
        'flexibility':  flexibility,
        'unpaired':     unpaired,
    }


def _flexibility_penalty(flexibility, deltaG):
    if flexibility > 0.3 and deltaG > -30:
        return 5.0 * (flexibility - 0.3)
    return 0.0


def _g4_bonus(g_score):
    if g_score > 20:
        return -5.0
    elif g_score > 10:
        return -2.0
    return 0.0


def _load_processed_ids(csv_path):
    import pandas as pd
    if not os.path.exists(csv_path):
        return set()
    try:
        df = pd.read_csv(csv_path)
        return set(df['id'].astype(str))
    except Exception:
        return set()


def _append_result(result_dict, csv_path):
    import pandas as pd
    columns = [
        "id", "Score_Combined", "Score_Interaction",
        "E_LJ", "E_Elec", "E_HBond",
        "Clashes", "Contacts",
        "deltaG_RNA", "G_Score",
        "Flexibility", "Hairpins", "Paired_Bases",
        "Score_RNA_Stability", "Score_G4_Bonus", "Flexibility_Penalty",
    ]
    file_exists = os.path.exists(csv_path)
    df_new = pd.DataFrame([result_dict], columns=columns)
    df_new.to_csv(csv_path, mode='a', header=not file_exists, index=False)


# =============================================================================
# MOTOR DE SCORING GPU
# =============================================================================

class _GPUScoringEngine:
    def __init__(self, device):
        self.device        = device
        self.coulomb_const = None   # se inicializa en _init_tensors
        self.dielectric    = None
        self.hbond_dist_opt = None
        self.hbond_dist_max = None
        self.hbond_energy  = None

    def _init_tensors(self):
        import torch
        d = self.device
        self.coulomb_const  = torch.tensor(332.0636, device=d)
        self.dielectric     = torch.tensor(4.0,      device=d)
        self.hbond_dist_opt = torch.tensor(2.8,      device=d)
        self.hbond_dist_max = torch.tensor(3.5,      device=d)
        self.hbond_energy   = torch.tensor(-3.0,     device=d)

    def prepare_params(self, params):
        import torch
        d = self.device
        radii      = torch.tensor([p['r']   for p in params], device=d)
        epsilons   = torch.tensor([p['eps'] for p in params], device=d)
        charges    = torch.tensor([p['q']   for p in params], device=d)
        is_donor   = torch.tensor(
            [1.0 if p['name'] in HBOND_DONORS    else 0.0 for p in params], device=d)
        is_acceptor = torch.tensor(
            [1.0 if p['name'] in HBOND_ACCEPTORS else 0.0 for p in params], device=d)
        return {'radii': radii, 'epsilons': epsilons, 'charges': charges,
                'is_donor': is_donor, 'is_acceptor': is_acceptor}

    def score(self, lig_coords, lig_p, enz_coords, enz_p, cutoff=6.0):
        import torch
        diff     = lig_coords.unsqueeze(1) - enz_coords.unsqueeze(0)
        dist     = torch.norm(diff, dim=2)
        mask     = dist < cutoff
        dist_s   = torch.where(dist > 0.1, dist, torch.tensor(0.1, device=self.device))

        # Lennard-Jones
        r_min   = lig_p['radii'].unsqueeze(1)   + enz_p['radii'].unsqueeze(0)
        epsilon = torch.sqrt(lig_p['epsilons'].unsqueeze(1) * enz_p['epsilons'].unsqueeze(0))
        ratio   = r_min / dist_s
        ratio6  = ratio ** 6
        e_lj_m  = epsilon * (ratio6 ** 2 - 2.0 * ratio6)
        e_lj_m  = torch.clamp(e_lj_m, -10.0, 100.0)
        e_lj_m  = torch.where(mask, e_lj_m, torch.zeros(1, device=self.device))
        e_lj      = e_lj_m.sum().item()
        n_clashes = (e_lj_m > 10.0).sum().item()
        n_contacts = (e_lj_m < -0.1).sum().item()

        # Electrostatica
        chg_prod = lig_p['charges'].unsqueeze(1) * enz_p['charges'].unsqueeze(0)
        e_el_m   = self.coulomb_const * chg_prod / (self.dielectric * dist_s)
        e_el_m   = torch.clamp(e_el_m, -20.0, 20.0)
        e_el_m   = torch.where(mask, e_el_m, torch.zeros(1, device=self.device))
        e_elec   = e_el_m.sum().item()

        # Puentes de hidrogeno
        hb_poss = ((lig_p['is_donor'].unsqueeze(1)    * enz_p['is_acceptor'].unsqueeze(0)) +
                   (lig_p['is_acceptor'].unsqueeze(1)  * enz_p['is_donor'].unsqueeze(0))) > 0.5
        hb_mask  = mask & hb_poss & (dist < self.hbond_dist_max)
        dist_dev = dist_s - self.hbond_dist_opt
        hb_fac   = torch.exp(-(dist_dev ** 2) / 0.5)
        e_hb_m   = self.hbond_energy * hb_fac
        e_hb_m   = torch.where(hb_mask, e_hb_m, torch.zeros(1, device=self.device))
        e_hbond  = e_hb_m.sum().item()

        total = e_lj + e_elec + e_hbond
        if n_clashes > 5:
            total += (n_clashes - 5) * 5.0

        return total, {
            'total': total, 'lj': e_lj, 'elec': e_elec, 'hbond': e_hbond,
            'clashes': int(n_clashes), 'contacts': int(n_contacts),
        }


# =============================================================================
# MOTOR PRINCIPAL
# =============================================================================

class _DockingEngine:
    def __init__(self, device):
        import torch
        self.device  = device
        self.scorer  = _GPUScoringEngine(device)
        self.scorer._init_tensors()
        self._gaussian = self._make_gaussian().to(device)

    def _make_gaussian(self, ks=5, sigma=SIGMA_SMOOTH):
        import torch
        coords = torch.arange(ks).float() - (ks - 1) / 2
        grid   = torch.stack(torch.meshgrid(coords, coords, coords, indexing='ij'), -1)
        dist2  = (grid ** 2).sum(-1)
        k = torch.exp(-dist2 / (2 * sigma ** 2))
        return (k / k.sum()).view(1, 1, ks, ks, ks)

    def get_atom_data(self, structure):
        import numpy as np
        coords = []
        params = []
        atoms_ref = []
        for atom in structure.get_atoms():
            res = atom.get_parent()
            if res.get_resname() in ('HOH', 'WAT', 'SOL'):
                continue
            coords.append(atom.get_coord())
            atoms_ref.append(atom)
            name    = atom.get_name()
            resname = res.get_resname()
            element = getattr(atom, 'element', name[0])
            r, eps  = get_vdw_params(name, resname)
            q       = get_partial_charge(name, resname)
            params.append({'r': r, 'eps': eps, 'q': q, 'name': name,
                           'res': resname, 'element': element})
        return np.array(coords), params, atoms_ref

    def voxelize(self, coords, params, center):
        import torch
        import torch.nn.functional as F
        import numpy as np
        grid = torch.zeros((4, GRID_SIZE, GRID_SIZE, GRID_SIZE),
                           dtype=torch.float32, device=self.device)
        idxs  = np.round((coords - center) / SPACING + GRID_SIZE / 2).astype(int)
        valid = ((idxs[:, 0] >= 0) & (idxs[:, 0] < GRID_SIZE) &
                 (idxs[:, 1] >= 0) & (idxs[:, 1] < GRID_SIZE) &
                 (idxs[:, 2] >= 0) & (idxs[:, 2] < GRID_SIZE))
        for idx, p in zip(idxs[valid], [params[i] for i, v in enumerate(valid) if v]):
            ix, iy, iz = int(idx[0]), int(idx[1]), int(idx[2])
            den = (p['r'] / 2.0) ** 3
            grid[0, ix, iy, iz] = max(grid[0, ix, iy, iz].item(), den)
            grid[1, ix, iy, iz] += p['q']
            if p['element'] == 'C' and abs(p['q']) < 0.1:
                grid[2, ix, iy, iz] = 1.0
            grid[3, ix, iy, iz] = max(grid[3, ix, iy, iz].item(), p['eps'])
        g = grid.unsqueeze(0)
        ch = [F.conv3d(g[:, c:c+1], self._gaussian, padding=2) for c in range(4)]
        return torch.cat(ch, dim=1).squeeze(0)

    def optimize(self, lig_coords, lig_params, enz_coords, enz_params,
                 rot, start_shift, center):
        import torch
        import numpy as np
        lc  = torch.tensor(lig_coords, dtype=torch.float32, device=self.device)
        ec  = torch.tensor(enz_coords, dtype=torch.float32, device=self.device)
        ctr = torch.tensor(center,     dtype=torch.float32, device=self.device)
        rt  = torch.tensor(rot,        dtype=torch.float32, device=self.device)
        lp  = self.scorer.prepare_params(lig_params)
        ep  = self.scorer.prepare_params(enz_params)
        shift = torch.tensor(start_shift, dtype=torch.float32, device=self.device)

        lig_mean = lc.mean(dim=0)
        enz_mean = ec.mean(dim=0)
        vec_out  = lig_mean - enz_mean
        norm     = torch.norm(vec_out)
        vec_out  = vec_out / norm if norm > 0.1 else torch.tensor([1., 0., 0.], device=self.device)

        best_score = 99999.0
        best_coords = best_comp = None
        step_size = 0.3

        for it in range(OPT_STEPS):
            centered = lc - ctr
            rotated  = torch.matmul(centered, rt.T)
            coords   = rotated + shift
            score, comp = self.scorer.score(coords, lp, ec, ep)

            if score < best_score:
                best_score  = score
                best_coords = coords.cpu().numpy()
                best_comp   = comp

            if comp['clashes'] > 3:
                step = vec_out * 0.5
            elif comp['clashes'] > 0:
                step = vec_out * 0.2
            else:
                grad = torch.zeros(3, device=self.device)
                for axis in range(3):
                    sp = shift.clone(); sp[axis] += step_size
                    cp = torch.matmul(lc - ctr, rt.T) + sp
                    s_plus, _ = self.scorer.score(cp, lp, ec, ep)
                    sm = shift.clone(); sm[axis] -= step_size
                    cm = torch.matmul(lc - ctr, rt.T) + sm
                    s_minus, _ = self.scorer.score(cm, lp, ec, ep)
                    grad[axis] = (s_plus - s_minus) / (2 * step_size)
                gn = torch.norm(grad)
                if gn > 0.01:
                    step = -grad / gn * step_size
                else:
                    break
            shift = shift + step
            if it > 50 and best_score < -20.0 and comp['clashes'] == 0:
                break

        return best_score, best_coords, best_comp

    def save_complex(self, enz_struct, apt_struct, final_coords, filepath):
        from Bio.PDB import PDBIO
        if final_coords is None:
            return
        _, _, apt_atoms = self.get_atom_data(apt_struct)
        for i, atom in enumerate(apt_atoms):
            atom.set_coord(final_coords[i])
        io = PDBIO()
        io.set_structure(enz_struct)
        io.save(filepath)
        io.set_structure(apt_struct)
        with open(filepath, 'a') as f:
            io.save(f, write_end=False)
        with open(filepath, 'a') as f:
            f.write("END\n")


# =============================================================================
# FUNCION PUBLICA
# =============================================================================

def run_itd_dock(enzyme_clean_path, aptamers_dir, csv_input, output_dir,
                 log_callback=None, progress_callback=None, stop_event=None):
    """
    Ejecuta el docking FFT+GPU de todos los aptameros vs la enzima.

    Soporta checkpoint: si output_dir/ranking_incremental.csv existe,
    retoma desde donde quedo (salta los IDs ya procesados).

    log_callback(str)
    progress_callback(procesados, total)
    stop_event: threading.Event para cancelacion

    Devuelve dict: {procesados, errores, saltados, csv_path}
    """
    import numpy as np
    import pandas as pd
    import torch
    import torch.nn.functional as F
    from Bio.PDB import PDBParser
    from scipy.spatial.transform import Rotation as R

    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    os.makedirs(output_dir, exist_ok=True)
    pdb_dir = os.path.join(output_dir, "pdbs")
    os.makedirs(pdb_dir, exist_ok=True)
    csv_output = os.path.join(output_dir, CSV_RANKING)

    DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    log(f"Dispositivo: {DEVICE}")
    if torch.cuda.is_available():
        log(f"GPU: {torch.cuda.get_device_name(0)}")
        log(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

    # ── Checkpoint ────────────────────────────────────────────────────────────
    processed_ids = _load_processed_ids(csv_output)
    log(f"IDs ya procesados (checkpoint): {len(processed_ids)}")

    # ── Cargar enzima ─────────────────────────────────────────────────────────
    log("Cargando enzima...")
    parser     = PDBParser(QUIET=True)
    engine     = _DockingEngine(DEVICE)
    enz_struct = parser.get_structure('enz', enzyme_clean_path)
    enz_coords, enz_params, _ = engine.get_atom_data(enz_struct)
    rec_center = np.mean(enz_coords, axis=0)
    log(f"  Atomos enzima: {len(enz_coords)}")

    if abortado():
        return {'procesados': 0, 'errores': 0, 'saltados': 0, 'csv_path': csv_output}

    # ── Voxelizar receptor ────────────────────────────────────────────────────
    log("Voxelizando receptor...")
    with torch.no_grad():
        rec_tensor = engine.voxelize(enz_coords, enz_params, rec_center)
        pad        = (FFT_SIZE - GRID_SIZE) // 2
        rec_padded = F.pad(rec_tensor, (pad,)*6).unsqueeze(0)
        rec_fft    = torch.fft.fftn(
            torch.complex(rec_padded[:, 0], rec_padded[:, 1]), dim=(-3, -2, -1)
        )

    # ── Rotaciones ────────────────────────────────────────────────────────────
    log("Generando rotaciones...")
    steps = range(0, 360, ROTATION_STEP)
    rots  = [R.from_euler('zxz', [a, b, c], degrees=True).as_matrix()
             for a in steps for b in range(0, 181, ROTATION_STEP) for c in steps]
    log(f"  Total rotaciones: {len(rots)}")

    lin  = torch.linspace(-1, 1, GRID_SIZE, device=DEVICE)
    mesh = torch.stack(torch.meshgrid(lin, lin, lin, indexing='ij'), dim=-1).unsqueeze(0)

    # ── CSV input ─────────────────────────────────────────────────────────────
    log(f"Cargando CSV: {os.path.basename(csv_input)}")
    df = pd.read_csv(csv_input)
    required = ['idaptamero', 'secuencia', 'estructura_secundaria', 'deltaG']
    missing  = [c for c in required if c not in df.columns]
    if missing:
        log(f"ERROR: Columnas faltantes en CSV: {missing}")
        log(f"Columnas disponibles: {list(df.columns)}")
        return {'procesados': 0, 'errores': 0, 'saltados': 0, 'csv_path': csv_output}

    # Normalizar columnas numericas con coma decimal
    for col in ['purinas_ratio', 'pirimidinas_ratio']:
        if col in df.columns and df[col].dtype == object:
            df[col] = df[col].astype(str).str.replace(',', '.').astype(float)

    total_apt    = len(df)
    pendientes   = total_apt - len(processed_ids)
    log(f"  Total: {total_apt}  |  Ya procesados: {len(processed_ids)}  |  Pendientes: {pendientes}")

    if pendientes == 0:
        log("Todos los aptameros ya estan procesados. Nada que hacer.")
        return {'procesados': 0, 'errores': 0, 'saltados': len(processed_ids), 'csv_path': csv_output}

    if progress_callback:
        progress_callback(0, pendientes)

    stats = {'procesados': 0, 'errores': 0, 'saltados': len(processed_ids)}

    # ── Loop principal ────────────────────────────────────────────────────────
    with torch.no_grad():
        for idx, row in df.iterrows():
            if abortado():
                break

            apt_id = str(row['idaptamero'])
            if apt_id in processed_ids:
                continue

            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

            pdb_path = os.path.join(aptamers_dir, f"{apt_id}.pdb")
            if not os.path.exists(pdb_path):
                log(f"[{apt_id}] PDB no encontrado: {pdb_path}")
                stats['errores'] += 1
                continue

            try:
                deltaG    = float(row['deltaG'])
                struct_2d = str(row['estructura_secundaria'])
                # Acepta 'G_Score' o 'G_Score_Calculado' segun la version del CSV
                g_col     = 'G_Score' if 'G_Score' in df.columns else 'G_Score_Calculado'
                g_score   = float(row[g_col]) if (g_col in row and pd.notna(row.get(g_col))) else 0.0

                sa  = _parse_secondary_structure(struct_2d)
                fp  = _flexibility_penalty(sa['flexibility'], deltaG)
                g4b = _g4_bonus(g_score)

                log(f"\n[{stats['procesados']+1}/{pendientes}] {apt_id}  "
                    f"dG={deltaG:.2f}  G4={g_score:.0f}  Flex={sa['flexibility']:.2f}")

                apt_struct = parser.get_structure(apt_id, pdb_path)
                lig_orig, lig_params, _ = engine.get_atom_data(apt_struct)
                lig_centered = lig_orig - np.mean(lig_orig, axis=0) + rec_center

                lig_tensor = engine.voxelize(lig_centered, lig_params, rec_center).unsqueeze(0)

                # ── Fase FFT ──────────────────────────────────────────────────
                candidates  = []
                num_batches = int(np.ceil(len(rots) / BATCH_SIZE))

                for b in range(num_batches):
                    if abortado():
                        break
                    batch_rots = rots[b * BATCH_SIZE: (b + 1) * BATCH_SIZE]
                    curr_bs    = len(batch_rots)
                    rot_t      = torch.tensor(np.array(batch_rots), dtype=torch.float32, device=DEVICE)
                    mesh_flat  = mesh.view(1, -1, 3).expand(curr_bs, -1, -1)
                    grid_rot   = (mesh_flat @ rot_t).view(curr_bs, GRID_SIZE, GRID_SIZE, GRID_SIZE, 3)
                    lig_rot    = F.grid_sample(
                        lig_tensor.expand(curr_bs, -1, -1, -1, -1),
                        grid_rot.flip(-1), align_corners=False, mode='bilinear',
                    )
                    lig_fft = torch.fft.fftn(
                        torch.complex(
                            F.pad(lig_rot[:, 0:1], (pad,)*6).squeeze(1),
                            F.pad(lig_rot[:, 1:2], (pad,)*6).squeeze(1),
                        ), dim=(-3, -2, -1)
                    )
                    corr = torch.fft.fftshift(
                        torch.fft.ifftn(rec_fft * torch.conj(lig_fft), dim=(-3, -2, -1)).real,
                        dim=(-3, -2, -1),
                    )
                    corr_flat = corr.view(curr_bs, -1)
                    top_vals, top_inds = torch.topk(corr_flat, k=3)
                    tv = top_vals.cpu().numpy()
                    ti = top_inds.cpu().numpy()
                    for i in range(curr_bs):
                        for k in range(3):
                            if tv[i, k] > 0.01:
                                flat_idx = ti[i, k]
                                ix, iy, iz = np.unravel_index(flat_idx, (FFT_SIZE,)*3)
                                shift = (np.array([ix, iy, iz]) - FFT_SIZE / 2) * SPACING + rec_center
                                candidates.append({
                                    'fft_score': tv[i, k],
                                    'rot':       batch_rots[i],
                                    'shift':     shift,
                                })

                if abortado():
                    break

                candidates.sort(key=lambda x: x['fft_score'], reverse=True)

                # ── Refinamiento GPU ──────────────────────────────────────────
                best_score = 99999.0
                best_coords = best_comp = None
                log(f"  Refinando top {TOP_K_CANDIDATES} candidatos...")
                for ci, cand in enumerate(candidates[:TOP_K_CANDIDATES]):
                    if abortado():
                        break
                    sc, co, cm = engine.optimize(
                        lig_centered, lig_params, enz_coords, enz_params,
                        cand['rot'], cand['shift'], rec_center,
                    )
                    if sc < best_score:
                        best_score  = sc
                        best_coords = co
                        best_comp   = cm

                if abortado():
                    break

                # ── Scoring multi-criterio ────────────────────────────────────
                s_interact  = best_score
                s_stability = deltaG * WEIGHT_STABILITY
                s_g4        = g4b * WEIGHT_G4
                s_combined  = s_interact * WEIGHT_ENERGY + s_stability + s_g4 + fp

                log(f"  Score={s_combined:.2f}  LJ={best_comp['lj']:.1f}  "
                    f"Elec={best_comp['elec']:.1f}  HB={best_comp['hbond']:.1f}  "
                    f"Clashes={best_comp['clashes']}")

                # ── Guardar PDB del complejo ──────────────────────────────────
                if s_combined < 0:
                    fname = f"complex_{apt_id}.pdb"
                elif s_combined < 50:
                    fname = f"complex_{apt_id}_weak.pdb"
                else:
                    fname = None

                if fname:
                    engine.save_complex(
                        enz_struct, apt_struct, best_coords,
                        os.path.join(pdb_dir, fname),
                    )

                # ── Checkpoint: guardar inmediatamente ────────────────────────
                _append_result({
                    "id":                  apt_id,
                    "Score_Combined":      s_combined,
                    "Score_Interaction":   s_interact,
                    "E_LJ":                best_comp['lj'],
                    "E_Elec":              best_comp['elec'],
                    "E_HBond":             best_comp['hbond'],
                    "Clashes":             best_comp['clashes'],
                    "Contacts":            best_comp['contacts'],
                    "deltaG_RNA":          deltaG,
                    "G_Score":             g_score,
                    "Flexibility":         sa['flexibility'],
                    "Hairpins":            sa['hairpins'],
                    "Paired_Bases":        sa['paired_bases'],
                    "Score_RNA_Stability": s_stability,
                    "Score_G4_Bonus":      s_g4,
                    "Flexibility_Penalty": fp,
                }, csv_output)

                stats['procesados'] += 1
                if progress_callback:
                    progress_callback(stats['procesados'], pendientes)

            except Exception as e:
                import traceback
                log(f"  ERROR en {apt_id}: {str(e).split(chr(10))[0]}")
                log(traceback.format_exc())
                stats['errores'] += 1

    stats['csv_path'] = csv_output
    log(f"\nDocking finalizado. Procesados={stats['procesados']}  "
        f"Errores={stats['errores']}  Saltados={stats['saltados']}")
    return stats
