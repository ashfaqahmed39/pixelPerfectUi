"""URL validation utilities."""

import re
import socket
from urllib.parse import urlparse
from typing import Tuple, Optional
import logging

logger = logging.getLogger(__name__)


def validate_url_format(url: str) -> Tuple[bool, Optional[str]]:
    """
    Validate URL format.
    
    Args:
        url: URL to validate
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not url or not isinstance(url, str):
        return False, "URL is required and must be a string"
    
    url = url.strip()
    
    # Check if URL has a scheme
    if not url.startswith(('http://', 'https://')):
        return False, "URL must start with http:// or https://"
    
    # Parse URL
    try:
        parsed = urlparse(url)
        
        if not parsed.netloc:
            return False, "Invalid URL format: missing domain name"
        
        # Check for valid domain format
        domain_pattern = r'^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$'
        domain = parsed.netloc.split(':')[0]  # Remove port if present
        
        if not re.match(domain_pattern, domain):
            return False, f"Invalid domain format: {domain}"
        
        return True, None
        
    except Exception as e:
        return False, f"Invalid URL format: {str(e)}"


def check_dns_resolution(url: str, timeout: int = 5) -> Tuple[bool, Optional[str]]:
    """
    Check if the domain can be resolved via DNS.
    
    Args:
        url: URL to check
        timeout: DNS resolution timeout in seconds
        
    Returns:
        Tuple of (is_resolvable, error_message)
    """
    try:
        parsed = urlparse(url)
        domain = parsed.netloc.split(':')[0]  # Remove port if present
        
        # Try to resolve the domain
        socket.setdefaulttimeout(timeout)
        socket.gethostbyname(domain)
        
        logger.info(f"DNS resolution successful for {domain}")
        return True, None
        
    except socket.gaierror as e:
        error_msg = f"Cannot resolve domain '{domain}'. Please check if the URL is correct and the website is accessible."
        logger.warning(f"DNS resolution failed for {domain}: {e}")
        return False, error_msg
        
    except socket.timeout:
        error_msg = f"DNS resolution timeout for '{domain}'. The domain server is not responding."
        logger.warning(f"DNS timeout for {domain}")
        return False, error_msg
        
    except Exception as e:
        error_msg = f"DNS check failed: {str(e)}"
        logger.error(f"Unexpected DNS error for {domain}: {e}")
        return False, error_msg


def validate_url(url: str, check_dns: bool = True) -> Tuple[bool, Optional[str]]:
    """
    Comprehensive URL validation.
    
    Args:
        url: URL to validate
        check_dns: Whether to perform DNS resolution check
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    # First check format
    is_valid, error = validate_url_format(url)
    if not is_valid:
        return False, error
    
    # Then check DNS if requested
    if check_dns:
        is_resolvable, error = check_dns_resolution(url)
        if not is_resolvable:
            return False, error
    
    return True, None
