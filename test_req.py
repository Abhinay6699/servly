import urllib.request
import urllib.error
import json

req = urllib.request.Request("http://127.0.0.1:8000/api/v1/create-request", method="POST")
req.add_header("Content-Type", "application/json")
data = json.dumps({
    "name": "Test User",
    "phone": "0000000000",
    "service_type": "Roadside",
    "distance": 5,
    "time_of_day": 12,
    "traffic_level": 2,
    "problem_description": "Test"
}).encode("utf-8")

try:
    response = urllib.request.urlopen(req, data=data)
    print("Success:", response.read().decode())
except urllib.error.HTTPError as e:
    print(f"HTTP Error {e.code}: {e.read().decode()}")
except urllib.error.URLError as e:
    print(f"URL Error: {e.reason}")
