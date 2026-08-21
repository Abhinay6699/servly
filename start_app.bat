@echo off
echo Starting Servly Application...

:: Start Backend in a new window
echo Starting FastAPI Backend...
start cmd /k "cd backend && venv\Scripts\activate && uvicorn main:app --reload"

:: Start Frontend in a new window
echo Starting Frontend Server...
start cmd /k "cd frontend && python -m http.server 8080"

echo.
echo Both servers are starting. Waiting a moment...
timeout /t 2 /nobreak >nul

echo Opening browser...
start http://localhost:8080/auth.html

echo.
echo Application launched! You can close this window now.
pause
