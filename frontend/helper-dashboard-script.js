const API = (typeof window !== 'undefined' && window.SERVLY_API_URL) 
    ? window.SERVLY_API_URL 
    : ((typeof window !== 'undefined' && (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'))
        ? "http://127.0.0.1:8000/api/v1" 
        : `${(typeof window !== 'undefined' ? window.location.origin : '')}/api/v1`);
const firebaseConfig = {
  apiKey: "AIzaSyBvidKeTNwzSmIJCPIxe6cXinFyhFj3eAs",
  authDomain: "iahrs-897a7.firebaseapp.com",
  projectId: "iahrs-897a7",
  storageBucket: "iahrs-897a7.firebasestorage.app",
  messagingSenderId: "764486376590",
  appId: "1:764486376590:web:94edb3d198777dd0e5bddf",
  measurementId: "G-R6GW2MDHRP"
};
let ui = null;
let firebaseInitialized = false;

async function authenticatedFetch(url, options = {}) {
    if (!options.headers) {
        options.headers = {};
    }
    if (url.startsWith(API)) {
        try {
            const user = firebase.auth().currentUser;
            if (user) {
                const token = await user.getIdToken();
                if (token) {
                    options.headers["Authorization"] = `Bearer ${token}`;
                }
            }
        } catch (err) {
            console.error("Error fetching Firebase token:", err);
        }
    }
    return fetch(url, options);
}


/* ---------------- PAGE NAVIGATION ---------------- */

function showPage(pageId) {

    const pages = document.querySelectorAll(".page");
    pages.forEach(p => p.classList.remove("active"));

    const page = document.getElementById(pageId);
    if (page) page.classList.add("active");

    const navBtns = document.querySelectorAll(".nav-btn");
    navBtns.forEach(btn => btn.classList.remove("active"));

    if (pageId === "dashboardPage") {
        navBtns[0]?.classList.add("active");
        loadDashboard();
    }
    if (pageId === "jobHistoryPage") {
        navBtns[1]?.classList.add("active");
        loadJobHistory();
    }
    if (pageId === "profilePage") {
        navBtns[2]?.classList.add("active");
        loadProfile();
    }
}

/* ---------------- LOGIN ---------------- */

document.addEventListener("DOMContentLoaded", () => {
    function initFirebase() {
        if (!firebaseInitialized) {
            firebase.initializeApp(firebaseConfig);
            firebaseInitialized = true;
        }
        
        firebase.auth().onAuthStateChanged(async (user) => {
            if (user) {
                await handleHelperSignedIn(user);
            } else {
                localStorage.removeItem("helper_name");
                showPage("loginPage");
                
                if (!ui) {
                    ui = new firebaseui.auth.AuthUI(firebase.auth());
                }
                const uiConfig = {
                    callbacks: {
                        signInSuccessWithAuthResult: function() { return false; }
                    },
                    signInFlow: 'popup',
                    signInOptions: [
                        firebase.auth.EmailAuthProvider.PROVIDER_ID,
                        firebase.auth.GoogleAuthProvider.PROVIDER_ID
                    ]
                };
                // Reset the UI widget if it was already started before
                if (ui.isPendingRedirect()) {
                    ui.start('#firebaseui-helper-auth-container', uiConfig);
                } else {
                    ui.reset();
                    ui.start('#firebaseui-helper-auth-container', uiConfig);
                }
            }
        });
    }

    async function handleHelperSignedIn(user) {
        const helperName = user.displayName || user.phoneNumber || "Helper";

        try {
            const token = await user.getIdToken();
            const res = await fetch(`${API}/helper-profile/${helperName}`, {
                headers: { "Authorization": `Bearer ${token}` }
            });
            if (res.ok) {
                localStorage.setItem("helper_name", helperName);
                showPage("dashboardPage");
                loadDashboard();
                loadRequests();
                loadActiveJob();
                startPolling();
            } else {
                alert(`User "${helperName}" is not registered as a helper in this system.`);
                await firebase.auth().signOut();
            }
        } catch (err) {
            console.error("Verification error:", err);
            // Fallback for local demo/development without backend validation
            localStorage.setItem("helper_name", helperName);
            showPage("dashboardPage");
            loadDashboard();
            loadRequests();
            loadActiveJob();
            startPolling();
        }
    }

    initFirebase();
});

/* ---------------- DASHBOARD DATA ---------------- */

async function loadDashboard() {

    const helper = localStorage.getItem("helper_name");

    if (!helper) return;

    try {
        const res = await authenticatedFetch(`${API}/helper-dashboard/${helper}`);
        const data = await res.json();

        // Update welcome message
        const welcomeMsg = document.querySelector(".nav-left h2");
        if (welcomeMsg) welcomeMsg.innerText = `Hello, ${helper}`;

        document.getElementById("activeJobs").innerText = data.active_jobs;
        document.getElementById("completedJobs").innerText = data.completed_jobs;
        document.getElementById("rating").innerText = data.rating;
        document.getElementById("reliability").innerText = data.reliability_score + "%";

    } catch (err) {

        console.log(err);

    }

}

/* ---------------- AVAILABILITY ---------------- */

document.addEventListener("change", async (e) => {

    if (e.target.id === "availabilityToggle") {

        const helper = localStorage.getItem("helper_name");

        const available = e.target.checked;

        await authenticatedFetch(`${API}/update-availability`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                helper_name: helper,
                is_available: available
            })
        });

        if (available)
            showNotification("You are now available", "success");
        else
            showNotification("You are now offline", "info");

    }

});

/* ---------------- LOAD REQUESTS ---------------- */

async function loadRequests() {

    const helper = localStorage.getItem("helper_name");
    if (!helper) return;

    try {
        const res = await authenticatedFetch(`${API}/helper-requests/${helper}`);
        const requests = await res.json();
        const container = document.getElementById("incomingRequestsContainer");
        // Keep track of the last seen request ID to avoid playing sound on every poll
        window.lastSeenRequestId = window.lastSeenRequestId || null;

        if (container) {
            if (requests && requests.length > 0) {
                const req = requests[0];
                
                // Play notification sound if this is a new request
                if (window.lastSeenRequestId !== req.id) {
                    window.lastSeenRequestId = req.id;
                    const audio = new Audio('https://assets.mixkit.co/active_storage/sfx/2869/2869-preview.mp3');
                    audio.play().catch(e => console.log("Audio play blocked by browser policy"));
                }

                container.innerHTML = `
                    <div class="request-card pulse">
                        <div class="request-header">
                            <h3>New Service Request</h3>
                            <span class="badge">Urgent</span>
                        </div>
                        <div class="request-detail">
                            <div class="detail-row"><span class="detail-label">Customer Name</span><span class="detail-value">${req.name}</span></div>
                            <div class="detail-row"><span class="detail-label">Service Type</span><span class="detail-value">${req.service_type}</span></div>
                            <div class="detail-row"><span class="detail-label">Location/Problem</span><span class="detail-value">${req.problem_description || "N/A"}</span></div>
                            <div class="detail-row"><span class="detail-label">Distance</span><span class="detail-value">${req.distance || "N/A"} km away</span></div>
                            <div class="detail-row"><span class="detail-label">Predicted ETA</span><span class="detail-value">${req.predicted_eta || "N/A"} minutes</span></div>
                        </div>
                        <div class="request-actions">
                            <button class="btn btn-success" onclick="acceptJob(${req.id})">Accept Job</button>
                            <button class="btn btn-outline" onclick="rejectJob()">Reject</button>
                        </div>
                    </div>
                `;
            } else {
                container.innerHTML = `<p style="text-align: center; margin-top: 2rem;">No incoming requests right now.</p>`;
            }
        }
    } catch(err) {
        console.error(err);
    }

}

/* ---------------- LOAD ACTIVE JOB ---------------- */
async function loadActiveJob() {
    const helper = localStorage.getItem("helper_name");
    if (!helper) return;
    try {
        const res = await authenticatedFetch(`${API}/active-job/${helper}`);
        const jobs = await res.json();
        const container = document.getElementById("activeJobContainer");
        if (container) {
            if (jobs && jobs.length > 0) {
                const job = jobs[0];
                const statusText = job.status === "Assigned" ? "Job Assigned" : (job.status === "Accepted" ? "Job Accepted" : "In Progress");
                
                container.innerHTML = `
                    <div class="job-status-card">
                        <div class="status-indicator active">
                            <div class="pulse-dot"></div>
                            <span>${statusText}</span>
                        </div>
                    </div>
                    <div class="info-card">
                        <h3>Customer Information</h3>
                        <div id="jobMapContainer" style="margin-bottom: 1rem;">
                             <div id="jobMap" style="width: 100%; height: 250px; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.1);"></div>
                        </div>
                        <div class="info-row">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2">
                                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" />
                            </svg>
                            <div><p class="info-label">Name</p><p class="info-value">${job.name}</p></div>
                        </div>
                        <div class="info-row">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#10B981" stroke-width="2">
                                <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />
                            </svg>
                            <div><p class="info-label">Contact Number</p><p class="info-value">${job.phone || "N/A"}</p></div>
                        </div>
                        <div class="info-row">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#F59E0B" stroke-width="2">
                                <rect x="3" y="3" width="18" height="18" rx="2" ry="2" /><line x1="9" y1="9" x2="15" y2="15" /><line x1="15" y1="9" x2="9" y2="15" />
                            </svg>
                            <div><p class="info-label">Problem Description/Location</p><p class="info-value">${job.problem_description || "N/A"}</p></div>
                        </div>
                    </div>
                    <div class="action-buttons-vertical">
                        ${job.status === "Assigned" ? `<button class="btn btn-primary" onclick="acceptJob(${job.id})" style="margin-bottom: 0.5rem;">Accept Job</button>` : ""}
                        <button class="btn btn-success" onclick="completeJob(${job.id})">Mark as Completed</button>
                    </div>
                `;

                // Try to initialize map if coordinates exist in problem_description
                // format: "LOCARION: [lat, lon]" or similar
                initJobMap(job.problem_description);

            } else {
                container.innerHTML = `<p style="text-align: center; margin-top: 2rem;">No active jobs at the moment.</p>`;
            }
        }
    } catch(err) {
        console.error(err);
    }
}

let helperPollInterval = null;
/* ---------------- MAP & ACTIONS ---------------- */

let currentJobMap = null;

function initJobMap(problemDescription) {
    if (!problemDescription) return;

    // Extract coordinates if they look like "[Lat: 12.3, Lon: 45.6]"
    const latMatch = problemDescription.match(/Lat:\s*([0-9.-]+)/);
    const lonMatch = problemDescription.match(/Lon:\s*([0-9.-]+)/);

    if (latMatch && lonMatch) {
        const lat = parseFloat(latMatch[1]);
        const lon = parseFloat(lonMatch[1]);

        setTimeout(() => {
            const mapDiv = document.getElementById("jobMap");
            if (!mapDiv) return;

            if (currentJobMap) {
                currentJobMap.remove();
            }

            currentJobMap = L.map('jobMap').setView([lat, lon], 15);
            L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                attribution: '&copy; OpenStreetMap contributors'
            }).addTo(currentJobMap);

            L.marker([lat, lon]).addTo(currentJobMap)
                .bindPopup('Customer Location')
                .openPopup();
        }, 100);
    }
}

async function acceptJob(requestId) {
    const helperName = localStorage.getItem("helper_name");
    try {
        const res = await authenticatedFetch(`${API}/accept-request`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                request_id: requestId,
                helper_name: helperName
            })
        });

        if (res.ok) {
            showNotification("Job accepted! Head to location.", "success");
            loadActiveJob();
        }
    } catch (err) {
        console.error(err);
    }
}

async function completeJob(requestId) {
    const helperName = localStorage.getItem("helper_name");
    try {
        const res = await authenticatedFetch(`${API}/complete-job`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                request_id: requestId,
                helper_name: helperName
            })
        });

        if (res.ok) {
            showNotification("Job completed! Well done.", "success");
            loadActiveJob();
            loadDashboard();
        }
    } catch (err) {
        console.error(err);
    }
}

function startPolling() {
    if (helperPollInterval) clearInterval(helperPollInterval);
    helperPollInterval = setInterval(() => {
        const helper = localStorage.getItem("helper_name");
        if (helper) {
            loadDashboard();
            loadRequests();
            loadActiveJob();
        }
    }, 5000);
}

// ===================================
// History & Profile Loaders
// ===================================

async function loadJobHistory() {
    const helper = localStorage.getItem("helper_name");
    if (!helper) return;

    try {
        const res = await authenticatedFetch(`${API}/job-history/${helper}`);
        const history = await res.json();
        const historyList = document.querySelector(".history-list");
        
        if (historyList) {
            if (history.length > 0) {
                historyList.innerHTML = history.map(item => `
                    <div class="history-item">
                        <div class="history-header">
                            <div>
                                <h4>${item.name}</h4>
                                <p class="history-service">${item.service_type}</p>
                            </div>
                            <div class="rating">
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="#F59E0B">
                                    <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
                                </svg>
                                <span>Completed</span>
                            </div>
                        </div>
                        <p class="history-date">Request ID: ${item.id}</p>
                    </div>
                `).join('');
            } else {
                historyList.innerHTML = `<p style="text-align: center; padding: 2rem;">No job history found.</p>`;
            }
        }
    } catch (err) {
        console.error(err);
    }
}

async function loadProfile() {
    const helperName = localStorage.getItem("helper_name");
    if (!helperName) return;

    try {
        const res = await authenticatedFetch(`${API}/helper-profile/${helperName}`);
        const profile = await res.json();
        
        // Update Profile Page UI
        const nameHeader = document.querySelector(".profile-header h3");
        if (nameHeader) nameHeader.innerText = profile.name;

        const serviceText = document.querySelector(".profile-service");
        if (serviceText) serviceText.innerText = profile.service_type;

        const statValues = document.querySelectorAll(".profile-stat-value");
        if (statValues.length >= 3) {
            statValues[0].innerText = profile.total_jobs;
            statValues[1].innerText = profile.rating;
            statValues[2].innerText = profile.reliability_score + "%";
        }

        const detailValues = document.querySelectorAll(".detail-value");
        if (detailValues.length >= 2) {
            detailValues[1].innerText = profile.phone;
        }

        const toggle = document.getElementById("profileAvailabilityToggle");
        if (toggle) toggle.checked = profile.is_available;

    } catch (err) {
        console.error(err);
    }
}

/* ---------------- LOGOUT ---------------- */

async function logout() {
    localStorage.removeItem("helper_name");
    if (helperPollInterval) clearInterval(helperPollInterval);
    try {
        await firebase.auth().signOut();
    } catch (e) {
        console.error("Firebase signout error:", e);
    }
    showPage("loginPage");
}

/* ---------------- NOTIFICATIONS ---------------- */

function showNotification(message, type = "info") {

    const existing = document.querySelector(".notification");
    if (existing) existing.remove();

    const colors = {
        success: "#10B981",
        info: "#2563EB",
        error: "#EF4444"
    };

    const box = document.createElement("div");

    box.className = "notification";
    box.innerText = message;

    box.style.cssText = `
        position:fixed;
        top:20px;
        left:50%;
        transform:translateX(-50%);
        background:${colors[type]};
        color:white;
        padding:12px 20px;
        border-radius:8px;
        font-weight:500;
        z-index:9999;
        box-shadow:0 4px 12px rgba(0,0,0,0.2);
    `;

    document.body.appendChild(box);

    setTimeout(() => {
        box.remove();
    }, 3000);

}

