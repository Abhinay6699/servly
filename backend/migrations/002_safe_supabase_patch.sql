-- ============================================================
-- Servly Migration 002: Safe Non-Destructive Supabase Patch
-- Run this in Supabase Dashboard -> SQL Editor (or psql)
-- Preserves all existing users (14), helpers (54), and requests (46)!
-- ============================================================

-- 1. Patch users table
ALTER TABLE users ADD COLUMN IF NOT EXISTS firebase_uid VARCHAR(128);
ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'customer';
ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_users_firebase_uid ON users(firebase_uid);
CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

-- 2. Patch helpers table
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS firebase_uid VARCHAR(128);
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS user_id INT;
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS skills TEXT[] DEFAULT '{}';
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS current_latitude DOUBLE PRECISION;
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS current_longitude DOUBLE PRECISION;
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE helpers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_helpers_service_type ON helpers(service_type);
CREATE INDEX IF NOT EXISTS idx_helpers_is_available ON helpers(is_available);
CREATE INDEX IF NOT EXISTS idx_helpers_reliability ON helpers(reliability_score DESC);

-- 3. Patch service_requests table
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS user_id INT;
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS firebase_uid VARCHAR(128);
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS assigned_helper_id INT;
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION;
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS address TEXT;
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_requests_status ON service_requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_service_type ON service_requests(service_type);
CREATE INDEX IF NOT EXISTS idx_requests_assigned_helper ON service_requests(assigned_helper);
CREATE INDEX IF NOT EXISTS idx_requests_firebase_uid ON service_requests(firebase_uid);

-- 4. Create service_categories table
CREATE TABLE IF NOT EXISTS service_categories (
    id SERIAL PRIMARY KEY,
    code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    icon VARCHAR(50),
    base_fee NUMERIC(10, 2) DEFAULT 0.00,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 5. Create status_history table
CREATE TABLE IF NOT EXISTS status_history (
    id SERIAL PRIMARY KEY,
    request_id INT REFERENCES service_requests(id) ON DELETE CASCADE,
    status VARCHAR(30) NOT NULL,
    changed_by VARCHAR(150),
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_status_history_req ON status_history(request_id);

-- 6. Create ratings table
CREATE TABLE IF NOT EXISTS ratings (
    id SERIAL PRIMARY KEY,
    request_id INT REFERENCES service_requests(id) ON DELETE CASCADE,
    helper_name VARCHAR(150) NOT NULL,
    rating NUMERIC(3, 2) NOT NULL CHECK (rating >= 1.0 AND rating <= 5.0),
    feedback TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 7. Seed service categories
INSERT INTO service_categories (code, name, description, icon, base_fee)
VALUES 
    ('Roadside', 'Roadside Assistance', 'Towing, battery jumpstart, flat tire, and fuel delivery.', 'car_crash', 49.99),
    ('Electrician', 'Electrical Services', 'Wiring, breakers, switches, and appliance installs.', 'bolt', 59.99),
    ('Plumber', 'Plumbing Support', 'Pipe leaks, unclogging, installations, and fixtures.', 'plumbing', 54.99),
    ('HVAC', 'HVAC & Climate', 'AC repair, heating maintenance, and thermostat setup.', 'ac_unit', 69.99),
    ('Carpenter', 'Carpentry & Woodwork', 'Furniture assembly, doors, cabinetry, and repairs.', 'handyman', 45.00),
    ('General', 'General Maintenance', 'Handyman tasks, odd jobs, and home upkeep.', 'build', 39.99)
ON CONFLICT (code) DO UPDATE SET 
    name = EXCLUDED.name,
    description = EXCLUDED.description,
    icon = EXCLUDED.icon,
    base_fee = EXCLUDED.base_fee;

-- 8. Seed specialized category helpers if missing
INSERT INTO helpers (name, phone, service_type, is_available, rating, total_jobs, reliability_score)
SELECT 'David Chen', '+1 (555) 456-7890', 'Plumber', true, 4.88, 115, 95.80
WHERE NOT EXISTS (SELECT 1 FROM helpers WHERE service_type = 'Plumber');

INSERT INTO helpers (name, phone, service_type, is_available, rating, total_jobs, reliability_score)
SELECT 'Sarah Jenkins', '+1 (555) 567-8901', 'HVAC', true, 4.92, 82, 97.10
WHERE NOT EXISTS (SELECT 1 FROM helpers WHERE service_type = 'HVAC');

INSERT INTO helpers (name, phone, service_type, is_available, rating, total_jobs, reliability_score)
SELECT 'Carlos Mendez', '+1 (555) 678-9012', 'Carpenter', true, 4.85, 67, 94.00
WHERE NOT EXISTS (SELECT 1 FROM helpers WHERE service_type = 'Carpenter');

INSERT INTO helpers (name, phone, service_type, is_available, rating, total_jobs, reliability_score)
SELECT 'Alex Mercer', '+1 (555) 789-0123', 'General', true, 4.89, 142, 96.50
WHERE NOT EXISTS (SELECT 1 FROM helpers WHERE service_type = 'General');

-- 9. Refresh PostgREST schema cache
NOTIFY pgrst, 'reload schema';
