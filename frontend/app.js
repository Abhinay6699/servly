// ============================================================
// Servly - Shared Application Logic
// ============================================================

const API = (typeof window !== 'undefined' && window.SERVLY_API_URL) 
    ? window.SERVLY_API_URL 
    : ((typeof window !== 'undefined' && (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'))
        ? "http://127.0.0.1:8000/api/v1" 
        : `${(typeof window !== 'undefined' ? window.location.origin : '')}/api/v1`);

// Firebase Configuration (from original script)
const firebaseConfig = {
  apiKey: "AIzaSyBvidKeTNwzSmIJCPIxe6cXinFyhFj3eAs",
  authDomain: "iahrs-897a7.firebaseapp.com",
  projectId: "iahrs-897a7",
  storageBucket: "iahrs-897a7.firebasestorage.app",
  messagingSenderId: "764486376590",
  appId: "1:764486376590:web:94edb3d198777dd0e5bddf",
  measurementId: "G-R6GW2MDHRP"
};

let firebaseInitialized = false;

// Initialize Firebase once
function initFirebase() {
    if (!firebaseInitialized) {
        if (typeof firebase !== 'undefined') {
            firebase.initializeApp(firebaseConfig);
            firebaseInitialized = true;
        } else {
            console.warn("Firebase SDK not loaded.");
        }
    }
}

// Ensure Firebase is initialized
initFirebase();

/**
 * Perform a fetch request with Firebase Authentication token if available.
 * Automatically retries once with a fresh token on 401 errors.
 */
async function authenticatedFetch(url, options = {}, _retried = false) {
    if (!options.headers) {
        options.headers = {};
    }
    
    // Add Firebase token to headers for API calls
    if (url.startsWith(API) && typeof firebase !== 'undefined') {
        try {
            const user = firebase.auth().currentUser;
            if (user) {
                // Force refresh token if this is a retry after 401
                const token = await user.getIdToken(_retried);
                if (token) {
                    options.headers["Authorization"] = `Bearer ${token}`;
                }
            }
        } catch (err) {
            console.error("Error fetching Firebase token:", err);
        }
    }

    const response = await fetch(url, options);

    // If we get a 401 and haven't retried yet, force-refresh the token and try once more
    if (response.status === 401 && !_retried && typeof firebase !== 'undefined') {
        const user = firebase.auth().currentUser;
        if (user) {
            console.warn("[Auth] Got 401, retrying with fresh token...");
            return authenticatedFetch(url, options, true);
        } else {
            // No current user — session expired, redirect to login
            handleSessionExpired();
        }
    }

    return response;
}

/**
 * Handle session expiry gracefully — clear state and redirect to auth.
 */
function handleSessionExpired() {
    console.warn("[Auth] Session expired. Redirecting to login.");
    AppState.remove('currentUser');
    // Avoid redirect loop if already on auth page
    if (!window.location.pathname.includes('auth.html')) {
        window.location.href = 'auth.html';
    }
}

// State Management via LocalStorage
const AppState = {
    set: (key, value) => {
        localStorage.setItem(`iahrs_${key}`, JSON.stringify(value));
    },
    get: (key, defaultValue = null) => {
        const val = localStorage.getItem(`iahrs_${key}`);
        return val ? JSON.parse(val) : defaultValue;
    },
    remove: (key) => {
        localStorage.removeItem(`iahrs_${key}`);
    },
    clear: () => {
        // Keep user_session intact if desired, but clear flow state
        const user = AppState.get('currentUser');
        localStorage.clear();
        if (user) AppState.set('currentUser', user);
    }
};

// Check Authentication Status
function requireAuth() {
    // Basic check: if no currentUser is in localStorage, redirect to auth.
    // In a real app, you'd wait for Firebase auth state to resolve.
    const user = AppState.get('currentUser');
    if (!user) {
        window.location.href = 'auth.html';
        return false;
    }
    return true;
}

// Redirect if already logged in
function redirectIfLoggedIn() {
    const user = AppState.get('currentUser');
    if (user) {
        // Only redirect if not already on index
        if (window.location.pathname.includes('auth.html') || window.location.pathname === '/' || window.location.pathname === '') {
            window.location.href = 'index.html';
        }
        return true;
    }
    return false;
}

// Watch Firebase Auth State (Syncs user and redirects)
if (typeof firebase !== 'undefined') {
    firebase.auth().onAuthStateChanged(async (user) => {
        if (user) {
            // Only sync and redirect if we don't already have the user in state
            // to avoid infinite loops on index.html
            const currentUser = AppState.get('currentUser');
            if (!currentUser || currentUser.id === undefined) {
                try {
                    const token = await user.getIdToken();
                    const reqBody = {
                        firebase_uid: user.uid,
                        name: user.displayName || "User",
                        phone: user.phoneNumber || null,
                        email: user.email || null
                    };

                    const res = await fetch(`${API}/sync-user`, {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json",
                            "Authorization": `Bearer ${token}`
                        },
                        body: JSON.stringify(reqBody)
                    });

                    if (res.ok) {
                        const data = await res.json();
                        AppState.set('currentUser', data.user);
                        
                        if (window.location.pathname.includes('auth.html') || window.location.pathname === '/' || window.location.pathname === '') {
                            window.location.href = 'index.html';
                        }
                    } else {
                        const errText = await res.text();
                        console.error("Backend error:", errText);
                        alert("Error syncing user: " + errText);
                    }
                } catch (err) {
                    console.error("User sync error:", err);
                    alert("Network error: " + err.message + ". Is the backend running at " + API + "?");
                }
            } else {
                // If user is already set, just redirect
                if (window.location.pathname.includes('auth.html') || window.location.pathname === '/' || window.location.pathname === '') {
                    window.location.href = 'index.html';
                }
            }
        }
    });
}

// Logout logic
async function handleLogout() {
    try {
        if (typeof firebase !== 'undefined') {
            await firebase.auth().signOut();
        }
    } catch (e) {
        console.error("Firebase signout error:", e);
    }
    localStorage.clear();
    window.location.href = 'auth.html';
}

// Navigation helpers
function updateBottomNav() {
    // Just highlights the active tab based on window.location
    const path = window.location.pathname;
    const links = document.querySelectorAll('nav a');
    links.forEach(link => {
        const href = link.getAttribute('href');
        if (href && path.includes(href) && href !== '#') {
            link.classList.add('text-primary');
            link.classList.remove('text-on-surface-variant');
        }
    });
}

document.addEventListener('DOMContentLoaded', () => {
    updateBottomNav();
});
