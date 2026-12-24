"""Физическое ядро суточного цифрового двойника.

Функции перенесены из исходного ноутбука без построения графиков и печати.
Изменения кинетики и материального баланса не выполнялись.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List

import numpy as np
from scipy.integrate import solve_ivp

PLANT_SETTINGS = {
    "reformer": {
        "T_inlet": 850.0,
        "Pressure": 25.0,
        "Nitrogen_flow": 10.0,
        "Catalyst_mass": 20.0,
        "Catalyst_activity": 1.0,
        "Burner_heat_flux": 6000000.0,
        "Heat_area": 0.2,
        "Tube_length": 15.0
    },
    "heat_recovery": {
        "T_out": 650.0,
        "Cp_gas": 35.0,
        "Steam_latent_heat": 2000.0
    },
    "shift": {
        "Reactor_length": 5.0,
        "Catalyst_mass": 10.0,
        "Pre_exp_factor": 1.0e6,
        "Activation_energy": 80000.0,
        "Cooling_factor": 0.0,
        "T_cool": 600.0
    },
    "ammonia": {
        "T_inlet": 673.0,
        "Pressure": 250.0,
        "Catalyst_mass": 50.0,
        "Cooling_factor": 0.005,
        "T_cool": 650.0,
        "Num_beds": 3,
        "Bed_length": 3.33,
        "Bypass_fractions": [0.25, 0.25],
        "Bypass_T": 500.0,
        "Dyson_Simon_2k": 1.7698e15,
        "Dyson_Simon_Ea": 170561.0,
        "Dyson_Simon_alpha": 0.5,
        "Effectiveness_factor": 0.05,
        "Catalyst_activity": 1.0,
        "Plant_Scale": 10000.0,
        "NH3_inlet_frac": 0.03
    },
    "urea": {
        "Residence_time": 30.0,
        "NH3_conc_inlet": 3.5,
        "CO2_conc_inlet": 1.0,
        "H2O_conc_inlet": 0.0,
        "k1": 0.05,
        "k2": 0.005,
        "k3": 0.6,
        "k4": 0.5
    }
}

def reforming_kinetics(T: float, p_ch4: float, p_h2o: float, p_h2: float, p_co: float, p_co2: float) -> List[float]:
    """
    Считает скорости трех реакций риформинга.
    """
    R_gas = 8.314
    k1 = 4.225e15 * np.exp(-240100.0 / (R_gas * T))
    k2 = 1.955e6 * np.exp(-67130.0 / (R_gas * T))
    k3 = 1.020e15 * np.exp(-243900.0 / (R_gas * T))
    
    K_co = 8.23e-5 * np.exp(70650.0 / (R_gas * T))
    K_ch4 = 6.65e-4 * np.exp(38280.0 / (R_gas * T))
    K_h2o = 1.77e5 * np.exp(-88680.0 / (R_gas * T))
    K_h2 = 6.12e-9 * np.exp(82900.0 / (R_gas * T))
    
    Keq1 = np.exp(-26830.0 / T + 30.114)
    Keq2 = np.exp(4400.0 / T - 4.036)
    Keq3 = np.exp(-22430.0 / T + 26.078)
    
    den = 1.0 + K_co * p_co + K_h2 * p_h2 + K_ch4 * p_ch4 + K_h2o * p_h2o / p_h2
    
    term1 = p_ch4 * p_h2o - (p_h2 ** 3 * p_co) / Keq1
    term2 = p_co * p_h2o - (p_h2 * p_co2) / Keq2
    term3 = p_ch4 * (p_h2o ** 2) - (p_h2 ** 4 * p_co2) / Keq3
    
    r1 = (k1 / (p_h2 ** 2.5)) * term1 / (den ** 2)
    r2 = (k2 / p_h2) * term2 / (den ** 2)
    r3 = (k3 / (p_h2 ** 3.5)) * term3 / (den ** 2)
    
    return [r1, r2, r3]

def reformer_odes(z: float, y: List[float], config: Dict[str, float]) -> List[float]:
    """
    Система дифференциальных уравнений по длине трубы.
    """
    f_ch4, f_h2o, f_co, f_co2, f_h2, T = y
    f_ch4, f_h2o = max(0.001, f_ch4), max(0.001, f_h2o)
    f_co, f_co2, f_h2 = max(0.001, f_co), max(0.001, f_co2), max(0.001, f_h2)
    f_total = f_ch4 + f_h2o + f_co + f_co2 + f_h2 + config["Nitrogen_flow"]
    p_ch4 = max(0.001, (f_ch4 / f_total) * config["Pressure"])
    p_h2o = max(0.001, (f_h2o / f_total) * config["Pressure"])
    p_co = max(0.001, (f_co / f_total) * config["Pressure"])
    p_co2 = max(0.001, (f_co2 / f_total) * config["Pressure"])
    p_h2 = max(0.001, (f_h2 / f_total) * config["Pressure"])
    r1, r2, r3 = reforming_kinetics(T, p_ch4, p_h2o, p_h2, p_co, p_co2)
    activity = config.get("Catalyst_activity", 1.0)
    r1, r2, r3 = r1 * activity, r2 * activity, r3 * activity
    df_ch4 = (-r1 - r3) * config["Catalyst_mass"]
    df_h2o = (-r1 - r2 - 2 * r3) * config["Catalyst_mass"]
    df_co = (r1 - r2) * config["Catalyst_mass"]
    df_co2 = (r2 + r3) * config["Catalyst_mass"]
    df_h2 = (3 * r1 + r2 + 4 * r3) * config["Catalyst_mass"]
    q_react = (r1 * 206100.0 + r2 * (-41150.0) + r3 * 164900.0) * config["Catalyst_mass"]
    dT_dz = (config["Burner_heat_flux"] * config["Heat_area"] - q_react) / (f_total * 30.0)
    return [df_ch4, df_h2o, df_co, df_co2, df_h2, dT_dz]

def shift_reactor_odes(z: float, y: List[float], config: Dict[str, float]) -> List[float]:
    """
    Система дифференциальных уравнений для реактора конверсии угарного газа.
    """
    f_co, f_h2o, f_co2, f_h2, T = y
    
    f_co = max(0.001, f_co)
    f_h2o = max(0.001, f_h2o)
    f_co2 = max(0.001, f_co2)
    f_h2 = max(0.001, f_h2)
    
    P = 25.0
    f_total = f_co + f_h2o + f_co2 + f_h2 + 10.0
    
    p_co = max(0.001, (f_co / f_total) * P)
    p_h2o = max(0.001, (f_h2o / f_total) * P)
    p_co2 = max(0.001, (f_co2 / f_total) * P)
    p_h2 = max(0.001, (f_h2 / f_total) * P)
    
    R_gas = 8.314
    
    k_rate = config["Pre_exp_factor"] * np.exp(-config["Activation_energy"] / (R_gas * T))
    K_eq = np.exp(4577.8 / T - 4.33)
    
    driving_force = p_co * p_h2o - (p_co2 * p_h2) / K_eq
    
    rate = k_rate * driving_force
    if rate < 0.0:
        rate = 0.0
        
    rate_scaled = rate * config["Catalyst_mass"]
    
    df_co = -rate_scaled
    df_h2o = -rate_scaled
    df_co2 = rate_scaled
    df_h2 = rate_scaled
    
    delta_H = -41150.0
    cp = 35.0
    dT_dz = (-delta_H * rate_scaled) / (f_total * cp) - config["Cooling_factor"] * (T - config["T_cool"])
    
    return [df_co, df_h2o, df_co2, df_h2, dT_dz]

def get_equilibrium_constant(T: float) -> float:
    """
    Считает константу равновесия для синтеза аммиака по формуле Гиллеспи-Битти.
    Давление в атмосферах.
    """
    log10_Kp = (-2.691122 * np.log10(T) 
                - 5.519265e-5 * T 
                + 1.848863e-7 * (T ** 2) 
                + (2001.6 / T) 
                + 2.6899)
    return 10 ** log10_Kp

def simulate_reformer(config: Dict[str, float]) -> Dict[str, Any]:
    """Расчет печи без графиков: нужен для sensitivity и пакетной генерации."""
    y0 = [100.0, 300.0, 0.1, 0.1, 0.1, config["T_inlet"]]
    sol = solve_ivp(
        reformer_odes, (0, config["Tube_length"]), y0, args=(config,),
        t_eval=np.linspace(0, config["Tube_length"], 100), method="BDF", max_step=0.1
    )
    if not sol.success:
        raise RuntimeError(f"Reformer ODE: {sol.message}")
    values = sol.y[:, -1]
    if not np.all(np.isfinite(sol.y)):
        raise RuntimeError("Reformer ODE: нефинитные значения")
    return {
        "f_ch4": float(values[0]), "f_h2o": float(values[1]),
        "f_co": float(values[2]), "f_co2": float(values[3]),
        "f_h2": float(values[4]), "T_out": float(values[5]),
        "methane_conv_pct": float((100.0 - values[0]) / 100.0 * 100.0),
        "max_temp": float(np.max(sol.y[5]))
    }

def simulate_shift(reformer_out: Dict[str, float], heat_config: Dict[str, float],
                   config: Dict[str, float]) -> Dict[str, float]:
    """Котел-утилизатор задает температуру входа; далее рассчитывается shift."""
    y0 = [reformer_out["f_co"], reformer_out["f_h2o"], reformer_out["f_co2"],
          reformer_out["f_h2"], heat_config["T_out"]]
    sol = solve_ivp(
        shift_reactor_odes, (0, config["Reactor_length"]), y0, args=(config,),
        method="BDF", max_step=0.1
    )
    if not sol.success or not np.all(np.isfinite(sol.y)):
        raise RuntimeError(f"Shift ODE: {sol.message}")
    values = sol.y[:, -1]
    return {"f_co": float(values[0]), "f_h2o": float(values[1]),
            "f_co2": float(values[2]), "f_h2": float(values[3]),
            "T_out": float(values[4])}

def effectiveness_dyson_simon(T, conversion_n2):
    """Azarhoosh et al. (2014), таблица 3 (эмпирическая корреляция для 15000 кПа)."""
    X = float(np.clip(conversion_n2, 0.0, 0.95))
    eta = (-17.539096 + 0.07696844*T + 6.900548*X
           - 1.08279e-4*T**2 - 26.4247*X**2
           + 4.92765e-8*T**3 + 38.9373*X**3)
    return float(np.clip(eta, 0.01, 1.0))

def fugacity_coefficients(T, P_atm):
    phi_n2 = (0.93431737 + 0.3101804e-3*T + 0.295896e-3*P_atm
              - 0.2707279e-6*T**2 + 0.477507e-6*P_atm**2)
    phi_h2 = np.exp(np.exp(-8.8402*T**0.125 + 0.541)*P_atm
                    - np.exp(-0.1263*T**0.5 - 15.980)*P_atm**2
                    + 300*np.exp(-0.011901*T - 5.941))
    phi_nh3 = (0.1438996 + 0.2028538e-2*T - 0.448762e-3*P_atm
               - 0.1142945e-5*T**2 + 0.2761216e-6*P_atm**2)
    return float(phi_n2), float(phi_h2), float(phi_nh3)

def ammonia_article_odes(z, y, config):
    """N2, H2, NH3, инерты, T; активности компонентов по статье."""
    f_n2, f_h2, f_nh3, f_inert, T = y
    f_n2, f_h2, f_nh3 = np.maximum([f_n2, f_h2, f_nh3], 1e-6)
    f_total = f_n2 + f_h2 + f_nh3 + max(f_inert, 0.0)
    P = config["Pressure"]
    phi_n2, phi_h2, phi_nh3 = fugacity_coefficients(T, P)
    a_n2 = max(1e-8, f_n2/f_total*phi_n2*P)
    a_h2 = max(1e-8, f_h2/f_total*phi_h2*P)
    a_nh3 = max(1e-8, f_nh3/f_total*phi_nh3*P)
    k = config["Dyson_Simon_2k"]*np.exp(-config["Dyson_Simon_Ea"]/(8.314*T))
    Kp = get_equilibrium_constant(T)
    alpha = config["Dyson_Simon_alpha"]
    driving = Kp**2*a_n2*(a_h2**3/a_nh3**2)**alpha - (a_nh3**2/a_h2**3)**(1-alpha)
    X = np.clip(1-f_n2/config["N2_feed_cumulative"], 0, .95)
    eta = (effectiveness_dyson_simon(T, X)
           if config.get("Effectiveness_mode") == "empirical"
           else config["Effectiveness_factor"])
    rate = max(0.0, k*driving*eta*config.get("Catalyst_activity", 1.0))
    r = rate*config["Catalyst_mass"]
    return [-r, -3*r, 2*r, 0.0, 92400*r/(f_total*35.0)]

def run_ammonia_article(config, total_feed=1000.0):
    comp = config.get("Feed_composition", {"N2": .213, "H2": .639, "NH3": .013, "Inert": .135})
    feed = total_feed*np.array([comp["N2"], comp["H2"], comp["NH3"], comp["Inert"]])
    bypass = config["Bypass_fractions"]
    y = list(feed*(1-sum(bypass)))+[config["T_inlet"]]
    cumulative_n2 = feed[0]
    bed_temps, bed_nh3 = [], []
    for bed in range(config["Num_beds"]):
        local = dict(config, N2_feed_cumulative=cumulative_n2)
        sol = solve_ivp(ammonia_article_odes, (0, config["Bed_length"]), y,
                        args=(local,), method="BDF", max_step=.05,
                        t_eval=np.linspace(0, config["Bed_length"], 50))
        if not sol.success or not np.all(np.isfinite(sol.y)):
            raise RuntimeError(sol.message)
        y = list(sol.y[:, -1])
        bed_temps.append(float(y[-1]))
        bed_nh3.append(float(y[2]/sum(y[:4])))
        if bed < config["Num_beds"]-1:
            added = feed*bypass[bed]
            old_total, added_total = sum(y[:4]), sum(added)
            T_mix = (y[-1]*old_total+config["Bypass_T"]*added_total)/(old_total+added_total)
            y[:4] = list(np.array(y[:4])+added)
            y[-1] = T_mix
            cumulative_n2 += added[0]
    return {"bed_outlet_temps": bed_temps, "nh3_outlet_frac": bed_nh3[-1],
            "bed_nh3_frac": bed_nh3, "state": y}



def nominal_settings() -> dict[str, Any]:
    """Возвращает независимую копию исходных настроек завода."""
    settings = copy.deepcopy(PLANT_SETTINGS)
    settings["reformer"].update({
        "T_inlet": 850.0,
        "Pressure": 25.0,
        "Burner_heat_flux": 6_000_000.0,
        "Catalyst_activity": 1.0,
    })
    settings["ammonia"].update({
        "Pressure": 217.0,
        "T_inlet": 673.0,
        "Catalyst_mass": 0.07,
        "Catalyst_activity": 1.0,
        "Effectiveness_mode": "empirical",
        "Feed_composition": {"N2": 0.213, "H2": 0.639, "NH3": 0.013, "Inert": 0.135},
    })
    return settings


def physical_point(settings: dict[str, Any], feed_scale: float = 1.0) -> dict[str, float]:
    """Рассчитывает один установившийся режим и потенциал выпуска карбамида.

    Потенциал выпуска выражен в условных молях и служит только для отношения
    выпуска при сбое к выпуску в исходном режиме. Абсолютная мощность завода
    задается отдельно в PlantConfig.
    """
    ref = simulate_reformer(settings["reformer"])
    shift = simulate_shift(ref, settings["heat_recovery"], settings["shift"])
    hydrogen_ratio = max(shift["f_h2"], 1e-9) / 286.34
    total_feed = 1000.0 * feed_scale * hydrogen_ratio
    amm_cfg = settings["ammonia"]
    amm = run_ammonia_article(amm_cfg, total_feed=total_feed)
    inlet_nh3 = total_feed * amm_cfg["Feed_composition"]["NH3"]
    outlet_nh3 = float(amm["state"][2])
    nh3_net = max(0.0, outlet_nh3 - inlet_nh3)
    co2_available = max(0.0, shift["f_co2"] * feed_scale * hydrogen_ratio)
    urea_potential = max(0.0, min(nh3_net / 2.0, co2_available))
    activity = float(amm_cfg.get("Catalyst_activity", 1.0))
    delta_p = (total_feed / 1000.0) ** 2 * (1.0 + 0.4 * (1.0 - activity))
    return {
        "T_reformer_out": float(ref["T_out"]),
        "T_bed1": float(amm["bed_outlet_temps"][0]),
        "T_bed2": float(amm["bed_outlet_temps"][1]),
        "T_bed3": float(amm["bed_outlet_temps"][2]),
        "Pressure": float(amm_cfg["Pressure"]),
        "NH3_outlet_frac": float(amm["nh3_outlet_frac"]),
        "CH4_slip": float(ref["f_ch4"]),
        "Delta_P": float(delta_p),
        "Burner_load": float(settings["reformer"]["Burner_heat_flux"] / 6e6),
        "CH4_feed": float(100.0 * feed_scale),
        "Steam_feed": float(300.0 * feed_scale),
        "Reformer_pressure": float(settings["reformer"]["Pressure"]),
        "nh3_net": float(nh3_net),
        "co2_available": float(co2_available),
        "urea_potential": float(urea_potential),
    }


def point_from_operating_parameters(
    catalyst_activity: float,
    pressure_atm: float,
    burner_heat_flux: float,
) -> dict[str, float]:
    """Рассчитывает режим для трех управляющих параметров сетки."""
    settings = nominal_settings()
    settings["ammonia"]["Catalyst_activity"] = float(catalyst_activity)
    settings["ammonia"]["Pressure"] = float(pressure_atm)
    settings["reformer"]["Burner_heat_flux"] = float(burner_heat_flux)
    return physical_point(settings)
