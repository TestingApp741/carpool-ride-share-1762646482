import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

from flask import Blueprint, request, jsonify, current_app, g
from werkzeug.security import generate_password_hash, check_password_hash
import jwt

from backend.database import db_session
from backend.models import User
from backend.utils.security import generate_jwt_token, verify_jwt_token

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

logger = logging.getLogger(__name__)


class AuthService:
    """
    Service layer encapsulating user authentication logic:
    registration, login, logout, token management, and session validation.
    """

    @staticmethod
    def register_user(email: str, password: str, full_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Registers a new user with hashed password.
        Raises ValueError if user already exists or input invalid.
        """
        if not email or not password:
            raise ValueError("Email and password are required for registration.")

        existing_user = User.query.filter_by(email=email.lower()).first()
        if existing_user:
            raise ValueError("User with this email already exists.")

        hashed_password = generate_password_hash(password)
        user = User(email=email.lower(), password_hash=hashed_password, full_name=full_name)
        db_session.add(user)
        db_session.commit()
        logger.info(f"Registered new user: {email}")
        return {"id": user.id, "email": user.email, "full_name": user.full_name}

    @staticmethod
    def authenticate_user(email: str, password: str) -> Optional[User]:
        """
        Validates user credentials.
        Returns User instance if valid, None otherwise.
        """
        if not email or not password:
            return None

        user = User.query.filter_by(email=email.lower()).first()
        if user and check_password_hash(user.password_hash, password):
            logger.debug(f"User authenticated: {email}")
            return user
        logger.warning(f"Failed authentication attempt for email: {email}")
        return None

    @staticmethod
    def generate_access_token(user_id: int, expires_in: int = 3600) -> str:
        """
        Generates a JWT access token for the user with expiration.
        """
        payload = {
            "sub": user_id,
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + timedelta(seconds=expires_in)
        }
        token = generate_jwt_token(payload)
        logger.debug(f"Generated access token for user_id: {user_id}")
        return token

    @staticmethod
    def verify_access_token(token: str) -> Optional[int]:
        """
        Verifies JWT token and returns user_id if valid.
        Returns None if invalid or expired.
        """
        try:
            payload = verify_jwt_token(token)
            user_id = payload.get("sub")
            logger.debug(f"Verified token for user_id: {user_id}")
            return user_id
        except Exception as e:
            logger.warning(f"Token verification failed: {str(e)}")
            return None


def login_required(f):
    """
    Decorator to protect routes requiring authentication.
    Validates JWT token from Authorization header.
    Sets g.current_user if valid.
    """
    from functools import wraps

    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Authorization header missing or malformed"}), 401

        token = auth_header[len("Bearer "):].strip()
        user_id = AuthService.verify_access_token(token)
        if not user_id:
            return jsonify({"error": "Invalid or expired token"}), 401

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 401

        g.current_user = user
        return f(*args, **kwargs)

    return decorated_function


@auth_bp.route('/register', methods=['POST'])
def register():
    """
    Endpoint to register a new user.
    Expects JSON with 'email', 'password', and optional 'full_name'.
    """
    data = request.get_json() or {}
    email = data.get("email")
    password = data.get("password")
    full_name = data.get("full_name")

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    try:
        user_info = AuthService.register_user(email=email, password=password, full_name=full_name)
        return jsonify({"message": "User registered successfully", "user": user_info}), 201
    except ValueError as ve:
        logger.info(f"Registration failed: {str(ve)}")
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        logger.error(f"Unexpected error during registration: {str(e)}")
        return jsonify({"error": "Internal server error"}), 500


@auth_bp.route('/login', methods=['POST'])
def login():
    """
    Endpoint to authenticate user and issue JWT token.
    Expects JSON with 'email' and 'password'.
    """
    data = request.get_json() or {}
    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    user = AuthService.authenticate_user(email=email, password=password)
    if not user:
        return jsonify({"error": "Invalid email or password"}), 401

    token = AuthService.generate_access_token(user_id=user.id)
    return jsonify({
        "message": "Login successful",
        "access_token": token,
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name
        }
    }), 200


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    """
    Endpoint to handle user logout.
    Since JWT is stateless, logout can be handled client-side by discarding token.
    Optionally, implement token blacklisting here.
    """
    # For stateless JWT, no server-side action required.
    # Placeholder for token revocation if implemented.
    return jsonify({"message": "Logout successful"}), 200


@auth_bp.route('/me', methods=['GET'])
@login_required
def get_current_user():
    """
    Endpoint to get current authenticated user's profile.
    """
    user = g.current_user
    return jsonify({
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "preferences": user.preferences if hasattr(user, 'preferences') else {}
    }), 200


def init_auth(app):
    """
    Initialize authentication blueprint and register with Flask app.
    """
    app.register_blueprint(auth_bp)
    logger.info("Authentication blueprint registered.")


# Optional: Flask before_request hook to load user from token for all requests if needed
@auth_bp.before_app_request
def load_user_from_token():
    """
    Load user from JWT token if Authorization header present.
    Sets g.current_user or None.
    """
    g.current_user = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer "):].strip()
        user_id = AuthService.verify_access_token(token)
        if user_id:
            user = User.query.get(user_id)
            if user:
                g.current_user = user
                logger.debug(f"Loaded user {user.email} from token.")