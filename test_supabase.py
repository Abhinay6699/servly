import os
import sys
from supabase import create_client
from dotenv import load_dotenv

load_dotenv("backend/.env")

url = os.environ.get("SUPABASE_URL")
key = os.environ.get("SUPABASE_KEY")
supabase = create_client(url, key)

try:
    # Try inserting a user with empty phone
    res = supabase.table("users").insert({
        "name": "Google User 1",
        "phone": "",
        "password": "clerk_auth"
    }).execute()
    print("Insert 1:", res.data)
    
    res2 = supabase.table("users").insert({
        "name": "Google User 2",
        "phone": "",
        "password": "clerk_auth"
    }).execute()
    print("Insert 2:", res2.data)
except Exception as e:
    print("Error inserting:", e)
