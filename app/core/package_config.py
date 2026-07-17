from pydantic import BaseModel
from typing import Dict

class BiologicalProfile(BaseModel):
    ideal_range: Dict[str, Dict[str, float]]
    base_weights: Dict[str, float]

class EnvironmentalFactors(BaseModel):
    vpd_high_slope: float
    vpd_low_slope: float
    uv_slope: float
    wind_slope: float
    pressure_slope: float
    factor_max_limit: float
    factor_min_limit: float

class RainStrategy(BaseModel):
    min_prob: float
    reduction_factor: float
    critical_moisture: float

class StabilityAndLearning(BaseModel):
    deadzone_threshold: float
    interference_limit: float
    learning_rate_alpha: float
    max_delta_step_percent: float
    outlier_threshold_percent: float
    confidence_weights: Dict[str, float]

class PumpHardware(BaseModel):
    min_ml: int
    max_ml: int
    safety_margin: float

class PlantPackageConfig(BaseModel):
    biological_profile: BiologicalProfile
    environmental_factors: EnvironmentalFactors
    rain_strategy: RainStrategy
    stability_and_learning: StabilityAndLearning
    pump_hardware: PumpHardware