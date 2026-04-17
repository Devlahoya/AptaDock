"""
Parametros de Force Field AMBER para docking RNA-Proteina
Basado en: AMBER ff14SB (proteinas) y ff99bsc0chiOL3 (RNA)
"""

import numpy as np

# ============================================================================
# RADIOS DE VAN DER WAALS (A) - AMBER ff14SB/ff99
# ============================================================================
VDW_RADII = {
    # Proteinas (atomos comunes)
    'C': 1.908,
    'CA': 1.908,
    'N': 1.824,
    'O': 1.6612,
    'S': 2.000,
    'H': 0.6000,

    # RNA (atomos especificos)
    'P': 2.15,
    'O1P': 1.50,
    'O2P': 1.50,
    "O5'": 1.6837,
    "C5'": 1.908,
    "C4'": 1.908,
    "O4'": 1.6837,
    "C3'": 1.908,
    "O3'": 1.6837,
    "C2'": 1.908,
    "O2'": 1.721,
    "C1'": 1.908,

    # Bases nitrogenadas
    'N1': 1.824,
    'N2': 1.824,
    'N3': 1.824,
    'N4': 1.824,
    'N6': 1.824,
    'N7': 1.824,
    'N9': 1.824,
    'C2': 1.908,
    'C4': 1.908,
    'C5': 1.908,
    'C6': 1.908,
    'C8': 1.908,
    'O2': 1.6612,
    'O4': 1.6612,
    'O6': 1.6612,
}

# ============================================================================
# PARAMETROS LENNARD-JONES: eps (kcal/mol)
# ============================================================================
LJ_EPSILON = {
    'C': 0.086,
    'CA': 0.086,
    'N': 0.170,
    'O': 0.210,
    'S': 0.250,
    'H': 0.0157,
    'P': 0.200,
    'O1P': 0.210,
    'O2P': 0.210,
}

# ============================================================================
# CARGAS PARCIALES (e-) - Promedio de residuos
# ============================================================================
PARTIAL_CHARGES = {
    'N': -0.4157,
    'CA': 0.0337,
    'C': 0.5973,
    'O': -0.5679,

    'P': 1.1662,
    'O1P': -0.7761,
    'O2P': -0.7761,
    "O5'": -0.4989,
    "C5'": -0.0069,
    "O3'": -0.5232,

    # Adenina
    'N1_A': -0.7615,
    'C2_A': 0.5875,
    'N3_A': -0.6997,
    'N6_A': -0.9019,
    'N7_A': -0.6175,
    'N9_A': -0.0251,

    # Guanina
    'N1_G': -0.4787,
    'C2_G': 0.7657,
    'N2_G': -0.9672,
    'N3_G': -0.6323,
    'O6_G': -0.5699,
    'N7_G': -0.5725,
    'N9_G': 0.0492,

    # Citosina
    'N1_C': -0.0484,
    'C2_C': 0.7538,
    'O2_C': -0.6252,
    'N3_C': -0.7584,
    'N4_C': -0.9530,

    # Uracilo
    'N1_U': -0.0363,
    'C2_U': 0.4687,
    'O2_U': -0.5477,
    'N3_U': -0.3549,
    'C4_U': 0.5952,
    'O4_U': -0.5761,
}

# ============================================================================
# PARAMETROS DE PUENTES DE HIDROGENO
# ============================================================================
HBOND_DONORS = {
    'N',
    "O2'",
    'N1', 'N2', 'N3', 'N4', 'N6', 'N7',
}

HBOND_ACCEPTORS = {
    'O',
    'O1P', 'O2P',
    'O2', 'O4', 'O6',
    "O2'", "O3'", "O4'", "O5'",
}

HBOND_DISTANCE_OPTIMAL = 2.8
HBOND_DISTANCE_MAX = 3.5
HBOND_ENERGY = -3.0
HBOND_ANGLE_OPTIMAL = 180.0
HBOND_ANGLE_CUTOFF = 120.0

# ============================================================================
# CONSTANTES FISICAS
# ============================================================================
COULOMB_CONSTANT = 332.0636
DIELECTRIC_CONSTANT = 4.0
DIELECTRIC_WATER = 80.0


# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

def get_vdw_params(atom_name, residue_name=None):
    if atom_name in VDW_RADII:
        r = VDW_RADII[atom_name]
        eps = LJ_EPSILON.get(atom_name, 0.1)
        return r, eps
    element = atom_name[0]
    r = VDW_RADII.get(element, 1.7)
    eps = LJ_EPSILON.get(element, 0.086)
    return r, eps


def get_partial_charge(atom_name, residue_name=None):
    if residue_name:
        key = f"{atom_name}_{residue_name}"
        if key in PARTIAL_CHARGES:
            return PARTIAL_CHARGES[key]
    if atom_name in PARTIAL_CHARGES:
        return PARTIAL_CHARGES[atom_name]
    return 0.0


def lennard_jones_energy(r, r1, r2, eps1, eps2):
    r_min = r1 + r2
    epsilon = np.sqrt(eps1 * eps2)
    if r < 0.01:
        return 999.9
    ratio = r_min / r
    energy = epsilon * (ratio**12 - 2 * ratio**6)
    return float(np.clip(energy, -10.0, 100.0))


def electrostatic_energy(r, q1, q2, dielectric=DIELECTRIC_CONSTANT):
    if r < 0.1:
        r = 0.1
    energy = COULOMB_CONSTANT * q1 * q2 / (dielectric * r)
    return float(np.clip(energy, -20.0, 20.0))


def hydrogen_bond_energy(r, angle_deg):
    if r > HBOND_DISTANCE_MAX:
        return 0.0
    if angle_deg < HBOND_ANGLE_CUTOFF:
        return 0.0
    dist_factor = np.exp(-((r - HBOND_DISTANCE_OPTIMAL)**2) / 0.5)
    angle_factor = np.cos(np.radians(180 - angle_deg))
    return float(HBOND_ENERGY * dist_factor * angle_factor)
