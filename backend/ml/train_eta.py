import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
import joblib
import os

np.random.seed(42)
data_size = 500

# Synthetic features calibrated for urban/suburban service calls
# Distance: 1 to 50 km
distance = np.random.uniform(1.0, 50.0, data_size)
# Time of day: 0 to 23 hours
time_of_day = np.random.randint(0, 24, data_size)
# Traffic level: 1 (free flow) to 5 (heavy gridlock)
traffic_level = np.random.randint(1, 6, data_size)

# ETA target function: 3 min/km + 5 min per traffic level + rush hour penalty (hours 8-10 and 17-19)
rush_hour_factor = np.where(((time_of_day >= 8) & (time_of_day <= 10)) | ((time_of_day >= 17) & (time_of_day <= 19)), 6.0, 1.5)
eta = (distance * 2.8) + (traffic_level * 4.5) + rush_hour_factor + np.random.normal(0, 2.0, data_size)
eta = np.maximum(5.0, eta) # minimum 5 minutes

X = np.column_stack([distance, time_of_day, traffic_level])
y = eta

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

model = LinearRegression()
model.fit(X_train, y_train)

y_pred = model.predict(X_test)

mae = mean_absolute_error(y_test, y_pred)
rmse = np.sqrt(mean_squared_error(y_test, y_pred))
r2 = r2_score(y_test, y_pred)

print("=" * 45)
print("  Servly ETA Prediction Model Evaluation")
print("=" * 45)
print(f"  Samples:    {data_size}")
print(f"  MAE:        {mae:.2f} minutes")
print(f"  RMSE:       {rmse:.2f} minutes")
print(f"  R2 Score:   {r2:.3f}")
print("=" * 45)

out_dir = os.path.dirname(os.path.abspath(__file__))
model_file = os.path.join(out_dir, "eta_model.pkl")
joblib.dump(model, model_file)
print(f"Model saved successfully to: {model_file}")
