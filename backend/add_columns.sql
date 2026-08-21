-- Run this SQL in your Supabase Dashboard → SQL Editor
-- This adds the missing columns needed for Google OAuth sign-in

-- Add clerk_id column to link Clerk auth users
ALTER TABLE users ADD COLUMN IF NOT EXISTS clerk_id TEXT UNIQUE;

-- Add email column for Google OAuth users (who may not have phone)
ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT;

-- Create an index on clerk_id for faster lookups
CREATE INDEX IF NOT EXISTS idx_users_clerk_id ON users (clerk_id);

-- Create an index on email for faster lookups
CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);
