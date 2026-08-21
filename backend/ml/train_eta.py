import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
import joblib

np.random.seed(42)
data_size = 200

distance = np.random.uniform(1, 20, data_size)
time_of_day = np.random.randint(0, 24, data_size)
traffic_level = np.random.randint(1, 5, data_size)

eta = (distance * 3) + (traffic_level * 5) + (time_of_day * 0.5) + np.random.normal(0, 2, data_size)

df = pd.DataFrame({
    "distance": distance,
    "time_of_day": time_of_day,
    "traffic_level": traffic_level,
    "eta": eta
})

X = df[["distance", "time_of_day", "traffic_level"]]
y = df["eta"]

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

model = LinearRegression()
model.fit(X_train, y_train)

y_pred = model.predict(X_test)

mae = mean_absolute_error(y_test, y_pred)
rmse = np.sqrt(mean_squared_error(y_test, y_pred))
r2 = r2_score(y_test, y_pred)

print("Model Evaluation Metrics:")
print("MAE:", round(mae, 2))
print("RMSE:", round(rmse, 2))
print("R2 Score:", round(r2, 2))

joblib.dump(model, "ml/eta_model.pkl")

print("ETA model trained and saved successfully!")