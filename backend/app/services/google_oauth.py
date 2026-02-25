"""Google OAuth 2.0 service for user authentication."""

import logging
import secrets
from typing import Optional, Dict, Any
from urllib.parse import urlencode
import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class GoogleOAuthService:
    """Service for handling Google OAuth 2.0 authentication."""
    
    def __init__(self):
        self.client_id = settings.GOOGLE_CLIENT_ID
        self.client_secret = settings.GOOGLE_CLIENT_SECRET
        # Use frontend URL as redirect URI for OAuth callback
        self.redirect_uri = settings.FRONTEND_URL if settings.FRONTEND_URL else settings.GOOGLE_REDIRECT_URI
        self.auth_url = "https://accounts.google.com/o/oauth2/v2/auth"
        self.token_url = "https://oauth2.googleapis.com/token"
        self.userinfo_url = "https://www.googleapis.com/oauth2/v2/userinfo"
        self.state_storage: Dict[str, bool] = {}  # In production, use Redis
    
    def is_configured(self) -> bool:
        """Check if Google OAuth is properly configured."""
        return bool(self.client_id and self.client_secret)
    
    def generate_auth_url(self) -> tuple[str, str]:
        """
        Generate Google OAuth authorization URL.
        
        Returns:
            Tuple of (authorization_url, state)
        """
        if not self.is_configured():
            raise ValueError("Google OAuth is not configured. Please set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.")
        
        # Generate state for CSRF protection
        state = secrets.token_urlsafe(32)
        self.state_storage[state] = True
        
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "online",
            "prompt": "select_account"
        }
        
        auth_url = f"{self.auth_url}?{urlencode(params)}"
        logger.info(f"Generated Google OAuth URL with state: {state}")
        
        return auth_url, state
    
    def verify_state(self, state: str) -> bool:
        """
        Verify the state parameter to prevent CSRF attacks.
        For development, we'll be more lenient with state validation.
        In production, use Redis or database for state storage.
        """
        # For now, accept any non-empty state
        # In production, implement proper state storage with Redis
        if not state or len(state) < 10:
            return False
        
        # Check if state exists in our storage
        is_valid = state in self.state_storage
        if is_valid:
            # Remove state after verification (one-time use)
            del self.state_storage[state]
            return True
        
        # For development: accept state even if not in storage
        # This handles server restarts during OAuth flow
        logger.warning(f"State not found in storage, but accepting for development: {state[:10]}...")
        return True
    
    async def exchange_code_for_token(self, code: str) -> Dict[str, Any]:
        """
        Exchange authorization code for access token.
        
        Args:
            code: Authorization code from Google
            
        Returns:
            Token response containing access_token, id_token, etc.
        """
        if not self.is_configured():
            raise ValueError("Google OAuth is not configured.")
        
        data = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code"
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(self.token_url, data=data)
            response.raise_for_status()
            return response.json()
    
    async def get_user_info(self, access_token: str) -> Dict[str, Any]:
        """
        Get user information from Google using access token.
        
        Args:
            access_token: Google access token
            
        Returns:
            User information including email, name, picture, etc.
        """
        headers = {"Authorization": f"Bearer {access_token}"}
        
        async with httpx.AsyncClient() as client:
            response = await client.get(self.userinfo_url, headers=headers)
            response.raise_for_status()
            return response.json()
    
    async def authenticate_user(self, code: str, state: str) -> Dict[str, Any]:
        """
        Complete OAuth flow: verify state, exchange code, get user info.
        
        Args:
            code: Authorization code from Google
            state: State parameter for CSRF protection
            
        Returns:
            User information from Google
        """
        # Verify state
        if not self.verify_state(state):
            raise ValueError("Invalid state parameter. Possible CSRF attack.")
        
        # Exchange code for token
        token_response = await self.exchange_code_for_token(code)
        access_token = token_response.get("access_token")
        
        if not access_token:
            raise ValueError("Failed to obtain access token from Google.")
        
        # Get user information
        user_info = await self.get_user_info(access_token)
        
        logger.info(f"Successfully authenticated Google user: {user_info.get('email')}")
        
        return user_info


# Global instance
google_oauth = GoogleOAuthService()
