import pandas as pd


def gas_table(economics):
    """Возвращает только газовые маршруты с понятными названиями столбцов."""
    columns = {
        "Источник": "Источник",
        "Тип завода / Технология": "Технология",
        "k_MMBtu_т_NH3_HHV": "Расход на аммиак",
        "k_MMBtu_т_карбамида_HHV": "Расход на карбамид",
        "База": "База",
    }
    result = economics[economics["Маршрут"] == "gas"][list(columns)].rename(columns=columns)
    return result.reset_index(drop=True)


def calculate_gas_cost(energy_per_ton, gas_price, annual_output):
    """Стоимость газа в долларах на тонну и годовые величины."""
    unit_cost = float(energy_per_ton) * float(gas_price)
    return {
        "unit_cost": unit_cost,
        "annual_cost": unit_cost * float(annual_output),
        "annual_energy": float(energy_per_ton) * float(annual_output),
    }


def scenario_table(economics, gas_price, annual_output):
    table = gas_table(economics).copy()
    table["Стоимость газа, долларов за тонну"] = table["Расход на карбамид"] * gas_price
    table["Годовые затраты, млн долларов"] = (
        table["Стоимость газа, долларов за тонну"] * annual_output / 1_000_000
    )
    table["Годовой расход энергии, млн MMBtu"] = table["Расход на карбамид"] * annual_output / 1_000_000
    return table.sort_values("Стоимость газа, долларов за тонну").reset_index(drop=True)


def export_scenario(row, gas_price, annual_output):
    return pd.DataFrame([{
        "Технология": row["Технология"],
        "Источник": row["Источник"],
        "Цена TTF, долларов за MMBtu": gas_price,
        "Годовой выпуск, тонн": annual_output,
        "Удельный расход, MMBtu на тонну карбамида": row["Расход на карбамид"],
        "Стоимость газа, долларов за тонну": row["Стоимость газа, долларов за тонну"],
        "Годовые затраты, млн долларов": row["Годовые затраты, млн долларов"],
        "База энергии": "HHV",
    }])
