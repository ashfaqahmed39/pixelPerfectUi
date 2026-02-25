"""Retry handler for network operations."""

import asyncio
import logging
from typing import Callable, Any, Optional, List
from functools import wraps

logger = logging.getLogger(__name__)


class NetworkError(Exception):
    """Custom exception for network-related errors."""
    pass


def is_network_error(error: Exception) -> bool:
    """
    Check if an error is network-related.
    
    Args:
        error: Exception to check
        
    Returns:
        True if error is network-related
    """
    error_str = str(error).lower()
    
    network_error_patterns = [
        'err_name_not_resolved',
        'err_connection_refused',
        'err_connection_reset',
        'err_connection_timed_out',
        'err_network_changed',
        'timeout',
        'timed out',
        'connection refused',
        'connection reset',
        'network is unreachable',
        'temporary failure in name resolution',
        'nodename nor servname provided',
        'name or service not known'
    ]
    
    return any(pattern in error_str for pattern in network_error_patterns)


def get_user_friendly_error(error: Exception) -> str:
    """
    Convert technical error to user-friendly message.
    
    Args:
        error: Exception to convert
        
    Returns:
        User-friendly error message
    """
    error_str = str(error).lower()
    
    if 'err_name_not_resolved' in error_str or 'name or service not known' in error_str:
        return "Cannot resolve the website domain. Please verify the URL is correct and the website exists."
    
    elif 'err_connection_refused' in error_str or 'connection refused' in error_str:
        return "Connection refused by the website. The website may be down or blocking automated access."
    
    elif 'err_connection_timed_out' in error_str or 'timed out' in error_str or 'timeout' in error_str:
        return "Connection timeout. The website is taking too long to respond. Please try again later."
    
    elif 'err_connection_reset' in error_str or 'connection reset' in error_str:
        return "Connection was reset by the website. This may be temporary, please try again."
    
    elif 'ssl' in error_str or 'certificate' in error_str:
        return "SSL/Certificate error. The website's security certificate may be invalid or expired."
    
    elif 'err_network_changed' in error_str:
        return "Network connection changed during the request. Please check your internet connection."
    
    else:
        return f"Network error: {str(error)}"


async def retry_async(
    func: Callable,
    *args,
    max_retries: int = 3,
    initial_delay: float = 2.0,
    backoff_factor: float = 2.0,
    timeout: Optional[float] = None,
    retry_on_errors: Optional[List[type]] = None,
    **kwargs
) -> Any:
    """
    Retry an async function with exponential backoff.
    
    Args:
        func: Async function to retry
        *args: Positional arguments for the function
        max_retries: Maximum number of retry attempts
        initial_delay: Initial delay between retries in seconds
        backoff_factor: Multiplier for delay after each retry
        timeout: Total timeout for all retries in seconds
        retry_on_errors: List of exception types to retry on (None = retry on all)
        **kwargs: Keyword arguments for the function
        
    Returns:
        Result from the function
        
    Raises:
        Last exception if all retries fail
    """
    last_exception = None
    delay = initial_delay
    start_time = asyncio.get_event_loop().time() if timeout else None
    
    for attempt in range(max_retries + 1):
        try:
            # Check timeout
            if timeout and start_time:
                elapsed = asyncio.get_event_loop().time() - start_time
                if elapsed >= timeout:
                    raise TimeoutError(f"Total retry timeout of {timeout}s exceeded")
            
            # Try the function
            if attempt > 0:
                logger.info(f"Retry attempt {attempt}/{max_retries} for {func.__name__}")
            
            result = await func(*args, **kwargs)
            
            if attempt > 0:
                logger.info(f"Success on retry attempt {attempt} for {func.__name__}")
            
            return result
            
        except Exception as e:
            last_exception = e
            
            # Check if we should retry this error
            if retry_on_errors and not isinstance(e, tuple(retry_on_errors)):
                logger.warning(f"Not retrying {func.__name__} - error type {type(e).__name__} not in retry list")
                raise
            
            # Check if it's a network error
            if not is_network_error(e):
                logger.warning(f"Not retrying {func.__name__} - not a network error: {e}")
                raise
            
            # If this was the last attempt, raise the error
            if attempt >= max_retries:
                user_friendly_msg = get_user_friendly_error(e)
                logger.error(f"All {max_retries} retries failed for {func.__name__}: {user_friendly_msg}")
                raise NetworkError(user_friendly_msg) from e
            
            # Log and wait before retry
            logger.warning(f"Network error in {func.__name__} (attempt {attempt + 1}/{max_retries + 1}): {e}")
            logger.info(f"Waiting {delay}s before retry...")
            
            await asyncio.sleep(delay)
            delay *= backoff_factor
    
    # Should never reach here, but just in case
    if last_exception:
        raise last_exception


def retry_async_decorator(
    max_retries: int = 3,
    initial_delay: float = 2.0,
    backoff_factor: float = 2.0,
    timeout: Optional[float] = None
):
    """
    Decorator for async functions to add retry logic.
    
    Args:
        max_retries: Maximum number of retry attempts
        initial_delay: Initial delay between retries in seconds
        backoff_factor: Multiplier for delay after each retry
        timeout: Total timeout for all retries in seconds
    """
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            return await retry_async(
                func,
                *args,
                max_retries=max_retries,
                initial_delay=initial_delay,
                backoff_factor=backoff_factor,
                timeout=timeout,
                **kwargs
            )
        return wrapper
    return decorator
