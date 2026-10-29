-- Servly Database Migration 001: Initial Schema
-- PostgreSQL / Supabase Migration

-- Enable UUID extension if not enabled
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. SERVICE CATEGORIES TABLE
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

-- 2. USERS TABLE
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    firebase_uid VARCHAR(128) UNIQUE,
    clerk_id VARCHAR(128) UNIQUE, -- legacy backward compatibility
    name VARCHAR(150) NOT NULL,
    email VARCHAR(255),
    phone VARCHAR(30),
    password VARCHAR(255) DEFAULT 'firebase_auth',
    role VARCHAR(20) DEFAULT 'customer' CHECK (role IN ('customer', 'helper', 'admin')),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_firebase_uid ON users(firebase_uid);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_phone ON users(phone);

-- 3. HELPERS TABLE
CREATE TABLE IF NOT EXISTS helpers (
    id SERIAL PRIMARY KEY,
    firebase_uid VARCHAR(128) UNIQUE,
    user_id INT REFERENCES users(id) ON DELETE SET NULL,
    name VARCHAR(150) NOT NULL,
    phone VARCHAR(30),
    password VARCHAR(255),
    service_type VARCHAR(50) NOT NULL,
    is_available BOOLEAN DEFAULT TRUE,
    rating NUMERIC(3, 2) DEFAULT 5.00,
    total_jobs INT DEFAULT 0,
    reliability_score NUMERIC(5, 2) DEFAULT 100.00,
    current_latitude DOUBLE PRECISION,
    current_longitude DOUBLE PRECISION,
    skills TEXT[] DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_helpers_service_type ON helpers(service_type);
CREATE INDEX IF NOT EXISTS idx_helpers_availability ON helpers(is_available);
CREATE INDEX IF NOT EXISTS idx_helpers_reliability ON helpers(reliability_score DESC);

-- 4. SERVICE REQUESTS TABLE
CREATE TABLE IF NOT EXISTS service_requests (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE SET NULL,
    firebase_uid VARCHAR(128),
    name VARCHAR(150) NOT NULL,
    phone VARCHAR(30) NOT NULL,
    service_type VARCHAR(50) NOT NULL,
    distance DOUBLE PRECISION NOT NULL CHECK (distance >= 0 AND distance <= 100),
    time_of_day INT NOT NULL CHECK (time_of_day >= 0 AND time_of_day <= 23),
    traffic_level INT NOT NULL CHECK (traffic_level >= 1 AND traffic_level <= 5),
    problem_description TEXT,
    predicted_eta DOUBLE PRECISION,
    assigned_helper VARCHAR(150) DEFAULT 'No helper available',
    assigned_helper_id INT REFERENCES helpers(id) ON DELETE SET NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'Requested' CHECK (status IN (
        'Requested', 'Assigned', 'Accepted', 'En Route', 'In Progress', 'Completed', 'Cancelled'
    )),
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    address TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_requests_status ON service_requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_service_type ON service_requests(service_type);
CREATE INDEX IF NOT EXISTS idx_requests_helper ON service_requests(assigned_helper);
CREATE INDEX IF NOT EXISTS idx_requests_created_at ON service_requests(created_at DESC);

-- 5. STATUS HISTORY TABLE
CREATE TABLE IF NOT EXISTS status_history (
    id SERIAL PRIMARY KEY,
    request_id INT REFERENCES service_requests(id) ON DELETE CASCADE,
    status VARCHAR(30) NOT NULL,
    changed_by VARCHAR(150),
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_status_history_req ON status_history(request_id);

-- 6. RATINGS TABLE
CREATE TABLE IF NOT EXISTS ratings (
    id SERIAL PRIMARY KEY,
    request_id INT REFERENCES service_requests(id) ON DELETE CASCADE,
    helper_name VARCHAR(150) NOT NULL,
    rating NUMERIC(3, 2) NOT NULL CHECK (rating >= 1.0 AND rating <= 5.0),
    feedback TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- SEED SERVICE CATEGORIES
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

-- SEED VERIFIED HELPERS (INITIAL ROSTER)
INSERT INTO helpers (name, phone, service_type, is_available, rating, total_jobs, reliability_score)
VALUES 
    ('Marcus Vance', '+1 (555) 234-5678', 'Roadside', true, 4.95, 128, 98.50),
    ('Elena Rostova', '+1 (555) 345-6789', 'Electrician', true, 4.90, 94, 96.20),
    ('David Chen', '+1 (555) 456-7890', 'Plumber', true, 4.88, 115, 95.80),
    ('Sarah Jenkins', '+1 (555) 567-8901', 'HVAC', true, 4.92, 82, 97.10),
    ('Carlos Mendez', '+1 (555) 678-9012', 'Carpenter', true, 4.85, 67, 94.00),
    ('Alex Mercer', '+1 (555) 789-0123', 'General', true, 4.89, 142, 96.50)
ON CONFLICT DO NOTHING;
