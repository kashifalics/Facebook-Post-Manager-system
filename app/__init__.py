# app/__init__.py
import os
from flask import Flask
from flask_migrate import Migrate
from flask_wtf import CSRFProtect
from .db import db
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

print("app/__init__.py loaded")

def create_app():
    app = Flask(__name__, instance_relative_config=True)

    # Get database URL from environment
    database_url = os.getenv('DATABASE_URL')
    if not database_url:
        # Fallback to SQLite for development if no DATABASE_URL
        database_url = 'sqlite:///scheduler.db'
    
    app.config.from_mapping(
        SECRET_KEY=os.getenv('SECRET_KEY', 'dev-secret-key'),
        SQLALCHEMY_DATABASE_URI=database_url,
        UPLOAD_FOLDER=os.path.join(app.root_path, 'static', 'uploads'),
        MAX_CONTENT_LENGTH=1024 * 1024 * 1024,  # Increased to 1 GB for large batch operations
        MAX_CONTENT_PATH=None,  # No path length limit
    )
    
    # Import and add PAGE_ACCESS_TOKENS to config for template access (lazy loaded)
    from .facebook_api import get_page_tokens
    # Only load tokens when needed, not at startup
    app.config['GET_PAGE_TOKENS'] = get_page_tokens

    app.config.from_pyfile('config.py', silent=True)

    # Properly disable CSRF protection for development
    app.config['WTF_CSRF_ENABLED'] = False
    app.config['WTF_CSRF_CHECK_DEFAULT'] = False

    # Initialize CSRF protection but disable it
    csrf = CSRFProtect(app)
    csrf.init_app(app)

    # Database engine options for better connection handling
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'pool_pre_ping': True,
        'pool_recycle': 300,  # Recycle connections every 5 minutes
        'pool_timeout': 20,   # Connection timeout
        'max_overflow': 10,   # Maximum overflow connections
        'pool_size': 5        # Connection pool size
    }

    # Initialize SQLAlchemy with the app
    db.init_app(app)
    
    # Initialize Flask-Migrate
    migrate = Migrate(app, db)

    # Import models after db initialization
    from . import models

    # Import and register blueprints
    from . import routes
    app.register_blueprint(routes.bp)

    with app.app_context():
        try:
            db.create_all()  # This will create all tables if they do not exist
        except Exception as e:
            print(f"Database initialization error: {e}")
            # Continue without database if there's an error

    return app
