# Servly

Servly is an on-demand service platform that connects users with trusted professionals for auto and home repairs. Whether you need a quick roadside assistance, an emergency electrician, or an HVAC inspection, Servly instantly matches you with the highest-rated available specialist.

## Features

- **On-Demand Requests**: Request Roadside, Electrician, HVAC, Plumbing, or other home services instantly.
- **Smart Assignment**: AI-driven assignment matches requests to the most reliable available specialist.
- **Real-time Status Tracking**: View real-time progress updates directly on your dashboard via WebSockets.
- **Helper Portal**: A dedicated interface for professionals to accept jobs and update their availability.
- **ML ETA Prediction**: Uses machine learning to calculate accurate arrival times based on traffic, distance, and time of day.
- **Secure Authentication**: Built with Firebase Auth for passwordless or secure credential-based access.

## Tech Stack

- **Frontend**: HTML5, Vanilla JavaScript, Tailwind CSS (Mobile-First Architecture)
- **Backend**: FastAPI (Python), Uvicorn, Pydantic, scikit-learn
- **Database**: Supabase (PostgreSQL)
- **Authentication**: Firebase Authentication
- **Real-time Comms**: WebSockets

## Running Locally

### 1. Requirements
- Python 3.10+
- A Supabase account and database instance
- A Firebase project

### 2. Setup

Clone the repository:
```bash
git clone https://github.com/Abhinay6699/servly.git
cd servly
```

Create a `.env` file in the `backend/` directory:
```env
SUPABASE_URL=https://your-supabase-url.supabase.co
SUPABASE_KEY=your-supabase-secret-key
```
*(Ensure your Firebase Admin SDK credentials JSON is also placed in the backend folder.)*

### 3. Launching

To start both the frontend server and backend API, simply run the startup script:
```cmd
start_app.bat
```

This will automatically:
1. Boot the FastAPI backend on `http://localhost:8000`.
2. Start the Frontend client on `http://localhost:8080`.
3. Open `http://localhost:8080/auth.html` in your default browser.

---
*Developed with a focus on beautiful mobile-first design and blazing-fast performance.*
