"""Physical parameters: default, lowest and highest value. The order is the memory layout of Params in enginesynth.cpp."""

BEFORE_FIRING = {
    'bore': (0.092, 0.05, 0.14), 'stroke': (0.0752, 0.04, 0.14), 'rod': (0.1407, 0.08, 0.25), 'compression': (12, 7, 16),
}

AFTER_FIRING = {
    'ivo': (346, 300, 400), 'ivc': (596, 520, 660), 'evo': (128, 90, 170), 'evc': (376, 340, 420), 'lift_in': (0.0118, 0.004, 0.016),
    'lift_ex': (0.0115, 0.004, 0.016), 'd_in': (0.035, 0.02, 0.05), 'd_ex': (0.0305, 0.018, 0.045), 'valves_in': (2, 1, 3), 'valves_ex': (2, 1, 2),
    'runner_len': (0.24, 0.05, 0.8), 'runner_d': (0.047, 0.025, 0.07), 'throttle_d': (0.048, 0.02, 0.1), 'plenum_v': (0.008, 0.001, 0.03),
    'snorkel_len': (0.38, 0.1, 1.5), 'snorkel_d': (0.075, 0.03, 0.15), 'idle_area': (0.0015, 0.0002, 0.08), 'header_len': (0.42, 0.1, 1.2),
    'header_spread': (0.12, 0, 0.6), 'header_d': (0.042, 0.025, 0.06), 'mid_len': (1.1, 0.2, 3), 'mid_d': (0.063, 0.035, 0.09),
    'cross': (0.45, 0, 1), 'pipe_len': (1.5, 0.2, 4), 'muf_len': (0.5, 0.1, 1.2), 'muf_ratio': (5, 1, 16), 'muf_absorb_db': (3, 0, 18),
    'muf_hz': (3200, 300, 16000), 'tail_len': (0.32, 0.05, 1), 'tail_d': (0.056, 0.03, 0.12), 't_header_idle': (620, 400, 900),
    't_header_load': (1080, 600, 1300), 't_tail_idle': (400, 300, 700), 't_tail_load': (760, 400, 1000), 'steepness': (0.85, 0, 2),
    'wave_loss': (0.3, 0, 4), 'wall_db': (0.8, 0, 6), 'wall_hz': (9000, 1000, 20000), 'burn_deg': (52, 25, 100), 'spark_deg': (22, 0, 45),
    'burn_eff': (0.86, 0.4, 1), 'cov_idle': (0.16, 0, 0.6), 'cov_load': (0.025, 0, 0.3), 'overrun_cut_rpm': (1500, 0, 20000),
    'cyl_spread': (0.05, 0, 0.4), 'inertia': (0.16, 0.03, 1), 'noise_port': (0.5, 0, 4), 'noise_tail': (0.35, 0, 4), 'noise_intake': (0.5, 0, 4),
    'valve_tick': (1, 0, 5), 'slap': (0.7, 0, 5), 'combustion_block': (1, 0, 5), 'injector': (0.6, 0, 5), 'chain': (0.5, 0, 5),
    'chain_order': (23, 5, 60), 'rolling': (0.6, 0, 5),
}

AFTER_MODES = {
    'starter_whine': (3, 0, 20), 'starter_teeth': (118, 30, 300), 'gain_tail': (1, 0, 8), 'gain_intake': (1, 0, 8), 'gain_block': (1, 0, 8),
    'gain_all': (0.015, 0, 2), 'compress': (0.25, 0.05, 1), 'overrun_db': (-14, -30, 6), 'presence': (0.8, 0, 6), 'rise_db': (1, -3, 4),
    'cab_tail': (0.01, 0, 0.3), 'cab_intake': (0.24, 0, 1), 'cab_block': (0.045, 0, 0.3), 'cab_struct': (0.016, 0, 0.3),
    'cab_tail_hz': (420, 60, 4000), 'cab_intake_hz': (1500, 100, 8000), 'cab_block_hz': (900, 100, 8000), 'cab_reverb': (0.3, 0, 3),
    'turbo': (0, 0, 3), 'turbo_lag': (0.35, 0.02, 2), 'turbo_hz': (7500, 1000, 16000), 'turbine_db': (0, 0, 18), 'turbine_hz': (4000, 300, 20000),
    'whoosh': (1, 0, 8), 'whistle': (1, 0, 8), 'dump': (1, 0, 8), 'tail_x': (0.55, 0.05, 1.2), 'tail_y': (-2.4, -3.5, 3.5), 'intake_y': (1.9, -3, 3),
    'engine_y': (1.35, -3, 3), 'bank_diff': (0.035, 0, 0.5), 'overrun_even': (0, 0, 40), 'pops': (0, 0, 2),
}

DEFAULTS = {**BEFORE_FIRING, **AFTER_FIRING, **AFTER_MODES}
BLOCK_MODES = [[310, 9, 0.5], [640, 12, 0.8], [1150, 14, 1.0], [1780, 16, 0.9], [2650, 18, 0.7], [3900, 20, 0.5], [5600, 22, 0.35], [7900, 22, 0.2]]
MAX_CYLINDERS, MAX_MODES = 16, 8
