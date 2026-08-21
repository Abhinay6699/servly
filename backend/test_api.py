import requests
import time

def test_api():
    base_url = "http://127.0.0.1:8000"
    
    # Wait a moment for server to fully start
    time.sleep(2)
    
    try:
        # Test 1: Root endpoint
        res = requests.get(f"{base_url}/")
        print(f"Root endpoint: {res.status_code} - {res.text}")
        assert res.status_code == 200, "Root endpoint failed"

        # Test 2: Unauthenticated request should fail (e.g. /api/v1/requests)
        res = requests.get(f"{base_url}/api/v1/requests?page=1&page_size=10")
        print(f"Requests endpoint (unauth): {res.status_code}")
        assert res.status_code == 403, f"Expected 403 Forbidden, got {res.status_code}"

        print("API Tests Passed Successfully!")
    except Exception as e:
        print(f"API Test Failed: {e}")

if __name__ == "__main__":
    test_api()
