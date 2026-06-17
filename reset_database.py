#!/usr/bin/env python3
"""
Database Reset Script
This script will completely reset your database with the new schema
"""

from app import create_app
from app.db import db
from app.models import ScheduledPostBatch, ScheduledPost

def reset_database():
    """Reset the database with new schema"""
    app = create_app()
    
    with app.app_context():
        print("Dropping all existing tables...")
        db.drop_all()
        
        print("Creating new tables...")
        db.create_all()
        
        print("Database reset successfully!")
        print("New schema created:")
        print("- scheduled_post_batch (id, created_at)")
        print("- scheduled_post (id, batch_id, page_id, text, media_type, media_filename, status, created_at)")

if __name__ == "__main__":
    reset_database() 