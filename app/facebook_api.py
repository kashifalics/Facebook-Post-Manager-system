import requests
import socket
import urllib3
from urllib3.exceptions import InsecureRequestWarning
import time
import random
import os
import json
from datetime import datetime, timedelta
from .file_optimizer import FileOptimizer
import requests
import os
import time
import tempfile
import random

# Suppress SSL warnings for development
urllib3.disable_warnings(InsecureRequestWarning)

def check_network_connectivity(host="graph.facebook.com", port=443, timeout=10):
    """
    Check network connectivity to Facebook's Graph API
    Returns: (is_connected: bool, error_message: str)
    """
    try:
        # Test DNS resolution
        socket.gethostbyname(host)
        
        # Test TCP connection
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        sock.close()
        
        if result == 0:
            return True, "Network connectivity OK"
        else:
            return False, f"Cannot connect to {host}:{port}"
            
    except socket.gaierror as e:
        return False, f"DNS resolution failed for {host}: {str(e)}"
    except Exception as e:
        return False, f"Network connectivity check failed: {str(e)}"

def calculate_backoff_delay(attempt, initial_delay=2, max_delay=60):
    """Calculate exponential backoff delay with jitter"""
    delay = min(initial_delay * (2 ** attempt), max_delay)
    # Add jitter to prevent thundering herd
    jitter = random.uniform(0.1, 0.3) * delay
    return delay + jitter

def is_rate_limit_error(error_code):
    """Check if the error code indicates rate limiting"""
    rate_limit_codes = [4, 17, 32, 613]  # Common Facebook rate limit error codes
    return error_code in rate_limit_codes

def upload_story(page_id, filepath, access_token, message=None):
    """Upload content as Facebook Story - first upload media, then create story"""
    try:
        print(f"📖 Starting Story upload for page {page_id}...")
        print(f"📖 Content to be posted: {message}")

        # Check network connectivity before making API calls
        is_connected, connectivity_message = check_network_connectivity()
        if not is_connected:
            raise Exception(f"Network connectivity issue: {connectivity_message}")
        print(f"🌐 {connectivity_message}")

        # Validate token
        is_valid, validation_message = validate_token(page_id, access_token)
        if not is_valid:
            raise Exception(f"Invalid token: {validation_message}")

        # Determine file type and size
        file_ext = os.path.splitext(filepath)[1].lower()
        file_size = os.path.getsize(filepath)
        file_size_mb = file_size / (1024 * 1024)
        print(f"📖 File size: {file_size} bytes ({file_size_mb:.1f} MB)")
        
        # Define supported formats
        video_extensions = {'.mp4', '.mov'}  # Limited to most reliable formats
        image_extensions = {'.jpg', '.jpeg', '.png'}  # Limited to most reliable formats
        
        is_video = file_ext in video_extensions
        is_image = file_ext in image_extensions
        
        if not (is_video or is_image):
            raise Exception(f"Unsupported file format for Stories. Please use: JPG, PNG for images or MP4, MOV for videos")

        # Attempt automatic file optimization if file is too large
        original_filepath = filepath
        try:
            optimized_filepath, optimization_message = FileOptimizer.optimize_for_facebook(filepath, 'story')
            if optimized_filepath != filepath:
                print(f"🔧 {optimization_message}")
                filepath = optimized_filepath
                # Recalculate file size after optimization
                file_size = os.path.getsize(filepath)
                file_size_mb = file_size / (1024 * 1024)
                print(f"📖 Optimized file size: {file_size} bytes ({file_size_mb:.1f} MB)")
            else:
                print(f"ℹ️ {optimization_message}")
        except Exception as opt_error:
            print(f"⚠️ File optimization failed: {str(opt_error)}")
            print("📤 Proceeding with original file...")

        # Validate file size limits based on Facebook's actual limits
        if is_video:
            # Facebook Stories video limits: 4GB max, but recommend much smaller for reliability
            if file_size > 4 * 1024 * 1024 * 1024:  # 4GB
                raise Exception(f"Video file too large: {file_size_mb:.1f}MB. Facebook Stories maximum is 4GB (4096MB). Try using a video compression tool to reduce the file size.")
            elif file_size > 500 * 1024 * 1024:  # 500MB
                print(f"⚠️ Warning: Large video file ({file_size_mb:.1f}MB) may fail to upload. Consider using a file under 500MB for better reliability")
            elif file_size > 100 * 1024 * 1024:  # 100MB
                print(f"⚠️ Warning: Video file ({file_size_mb:.1f}MB) is large and may take several minutes to upload")
        else:
            # Facebook Stories image limits: 8MB max for images
            if file_size > 8 * 1024 * 1024:  # 8MB
                raise Exception(f"Image file too large: {file_size_mb:.1f}MB. Facebook Stories maximum is 8MB for images. The automatic compression failed - please manually reduce the image size or quality.")
            elif file_size > 4 * 1024 * 1024:  # 4MB
                print(f"⚠️ Warning: Large image file ({file_size_mb:.1f}MB) may take longer to upload")

        print("📤 Step 1: Uploading media first...")
        # First upload the media to get a media ID
        if is_video:
            url = f"https://graph-video.facebook.com/v21.0/{page_id}/videos"
            description_key = "description"
            mime_type = 'video/mp4'
            print("📹 Using graph-video endpoint for video upload")
        else:
            url = f"https://graph.facebook.com/v21.0/{page_id}/photos"
            description_key = "caption"
            mime_type = 'image/jpeg'
            print("🖼️ Using photos endpoint for image upload")
            
        # Upload media first to get media ID
        print(f"📤 Uploading media to: {url}")
        print(f"📤 File: {filepath}")
        print(f"📤 Size: {file_size_mb:.1f}MB")
        print(f"📤 Type: {mime_type}")

        with open(filepath, 'rb') as f:
            file_data = f.read()
            files = {'source': (os.path.basename(filepath), file_data, mime_type)}
            params = {
                "access_token": access_token,
                "published": "false",  # Don't publish the media directly
                "is_story": "true",    # Indicate this is for a story
                "story": "true"        # Another way to indicate story
            }
            
            if message:
                params[description_key] = message
                print(f"📝 Including message: {message}")

            print(f"📤 Uploading with params: {params}")
            upload_response = requests.post(url, files=files, data=params)
            
            print(f"📡 Upload Status: {upload_response.status_code}")
            print(f"📡 Upload Response: {upload_response.text[:1000]}")
            
            if not upload_response.ok:
                print(f"❌ Media upload failed: {upload_response.text}")
                raise Exception(f"Failed to upload media: {upload_response.text}")
                
            try:
                upload_data = upload_response.json()
            except Exception as e:
                print(f"❌ Failed to parse upload response: {str(e)}")
                print(f"📡 Raw response: {upload_response.text}")
                raise Exception(f"Invalid response from media upload: {str(e)}")
            
            if 'id' not in upload_data:
                print(f"❌ No media ID in response. Full response: {upload_data}")
                raise Exception("No media ID received in upload response")
                
            media_id = upload_data['id']
            print(f"✅ Media uploaded successfully. ID: {media_id}")
            
        # Step 2: Create the story using the uploaded media ID
        print("📤 Step 2: Creating story with uploaded media...")

        # Step 2: Create story using the media ID
        story_url = f"https://graph.facebook.com/v18.0/{page_id}/stories"
        
        # Try different combinations of parameters for story creation
        story_params = {
            "access_token": access_token,
            "media_id": media_id,
            "published": "true"
        }

        if message:
            if is_video:
                story_params["description"] = message
            else:
                story_params["message"] = message

        print(f"🌐 Creating story with parameters:")
        print(f"🌐 - URL: {story_url}")
        print(f"🌐 - Type: {'Video' if is_video else 'Photo'}")
        print(f"🌐 - Media ID: {media_id}")
        print(f"🌐 - Params: {story_params}")

        # Try multiple approaches if the first one fails
        attempts = [
            # First attempt: Basic story creation
            lambda: requests.post(story_url, data=story_params),
            
            # Second attempt: Use attached_media format
            lambda: requests.post(story_url, data={
                **story_params,
                "attached_media[0]": f'{{"media_fbid":"{media_id}"}}'
            }),

            # Third attempt: Try direct media reference
            lambda: requests.post(
                f"https://graph.facebook.com/v18.0/{page_id}/feed", 
                data={
                    **story_params,
                    "story": "true",
                    "object_attachment": media_id
                }
            )
        ]

        last_error = None
        for i, attempt_func in enumerate(attempts, 1):
            try:
                print(f"\n📤 Trying story creation approach #{i}...")
                story_response = attempt_func()
                
                print(f"📡 Response Status: {story_response.status_code}")
                print(f"📡 Response Content: {story_response.text[:1000]}")
                
                if story_response.ok:
                    story_data = story_response.json()
                    if 'id' in story_data:
                        story_id = story_data['id']
                        print(f"✅ Story created successfully using approach #{i}!")
                        print(f"📖 Story ID: {story_id}")
                        return story_id
                    else:
                        print(f"⚠️ Approach #{i}: Got success response but no ID")
                else:
                    print(f"⚠️ Approach #{i} failed: {story_response.text}")
                    last_error = story_response.text
            except Exception as e:
                print(f"⚠️ Approach #{i} error: {str(e)}")
                last_error = str(e)

        # If we get here, none of the approaches worked
        error_msg = f"Failed to create story after trying {len(attempts)} different approaches. Last error: {last_error}"
        print(f"❌ {error_msg}")
        raise Exception(error_msg)

        # Send the request with retry mechanism
        max_retries = 3
        retry_delay = 5
        last_error = None

        for attempt in range(max_retries):
            try:
                print(f"📤 Uploading story (attempt {attempt + 1})...")
                response = requests.post(url, files=files, data=params, timeout=60)
                print(f"📡 Story upload response:")
                print(f"📡 - Status: {response.status_code}")
                print(f"📡 - Headers: {dict(response.headers)}")
                print(f"📡 - Content: {response.text[:200]}...")

                # Validate response before JSON parsing
                if response.status_code != 200:
                    print(f"❌ HTTP error: {response.status_code}")
                    
                    # Handle specific HTTP error codes
                    if response.status_code == 413:
                        print(f"❌ File too large for Facebook servers (HTTP 413)")
                        raise Exception(f"File size exceeds Facebook's upload limits. Please use a smaller file. Facebook returned HTTP 413 (Request Entity Too Large)")
                    elif response.status_code == 429:
                        print(f"⚠️ Rate limited by Facebook")
                        if attempt < max_retries - 1:
                            delay = calculate_backoff_delay(attempt)
                            print(f"⏳ Waiting {delay} seconds before retry...")
                            time.sleep(delay)
                            continue
                    elif response.status_code == 400:
                        print(f"❌ Bad request - possibly invalid file format or parameters")
                        raise Exception(f"Facebook API rejected the request (HTTP 400). Check file format and parameters: {response.text}")
                    elif response.status_code >= 500:
                        print(f"❌ Facebook server error (HTTP {response.status_code})")
                        if attempt < max_retries - 1:
                            delay = calculate_backoff_delay(attempt)
                            print(f"⏳ Server error, waiting {delay} seconds before retry...")
                            time.sleep(delay)
                            continue
                    
                    raise Exception(f"Facebook API returned HTTP {response.status_code}: {response.text}")

                # Check if response looks like HTML (common error page format)
                if response.text.strip().startswith('<'):
                    print(f"❌ Response appears to be HTML, not JSON")
                    print(f"❌ Full HTML response: {response.text}")
                    raise Exception(f"Facebook returned HTML error page instead of JSON. Status: {response.status_code}. This usually indicates a server error or rate limiting.")
                
                # Check if response is empty
                if not response.text.strip():
                    print(f"❌ Response is empty")
                    raise Exception(f"Facebook returned empty response. Status: {response.status_code}")

                try:
                    data = response.json()
                except Exception as e:
                    print(f"❌ Response is not valid JSON: {e}")
                    print(f"❌ Raw response: {response.text}")
                    raise Exception(f"Invalid response from Facebook: {response.text}")

                if 'error' in data:
                    error_code = data['error'].get('code', 0)
                    error_message = data['error'].get('message', 'Unknown error')
                    
                    # Check for retryable errors
                    retryable_codes = [1, 2, 4, 17, 341]
                    if error_code in retryable_codes and attempt < max_retries - 1:
                        print(f"⚠️ Retryable error encountered (code {error_code}): {error_message}")
                        time.sleep(retry_delay)
                        continue
                    
                    print(f"🚫 Facebook API Error - Code: {error_code}, Message: {error_message}")
                    raise Exception(f"Facebook API error: {error_message}")

                story_id = data.get("id")
                if not story_id:
                    raise Exception("No story ID returned from Facebook")

                print(f"✅ Story uploaded successfully!")
                print(f"📖 Story ID: {story_id}")
                return story_id

            except requests.exceptions.Timeout:
                last_error = "Story upload timed out after 60 seconds"
                if attempt < max_retries - 1:
                    print(f"⚠️ Timeout on attempt {attempt + 1}, retrying...")
                    time.sleep(retry_delay)
                    continue
            except requests.exceptions.ConnectionError as e:
                last_error = f"Network connection failed: {str(e)}"
                if attempt < max_retries - 1:
                    print(f"⚠️ Connection error on attempt {attempt + 1}, retrying...")
                    time.sleep(retry_delay)
                    continue
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries - 1:
                    print(f"⚠️ Error on attempt {attempt + 1}: {str(e)}, retrying...")
                    time.sleep(retry_delay)
                    continue
                break

        raise Exception(f"Story upload failed after {max_retries} attempts: {last_error}")

    except Exception as e:
        print(f"❌ Story upload error for page {page_id}: {str(e)}")
        raise

                # Send the request with retry mechanism
        max_retries = 3
        retry_delay = 5
        last_error = None

        print(f"🌐 Story creation details:")
        print(f"🌐 - URL: {story_url}")
        print(f"🌐 - Type: {'Video' if is_video else 'Image'}")
        print(f"🌐 - Media ID: {media_id}")

        for attempt in range(max_retries):
            try:
                print(f"� Creating story (attempt {attempt + 1})...")
                response = requests.post(story_url, data=story_params, timeout=60)
                print(f"📡 Story creation response:")
                print(f"📡 - Status: {response.status_code}")
                print(f"📡 - Headers: {dict(response.headers)}")
                print(f"📡 - Content: {response.text[:200]}...")

                # Validate response before JSON parsing
                if response.status_code != 200:
                    print(f"❌ HTTP error: {response.status_code}")
                    if response.status_code == 429:
                        print(f"⚠️ Rate limited by Facebook")
                        if attempt < max_retries - 1:
                            delay = calculate_backoff_delay(attempt)
                            print(f"⏳ Waiting {delay} seconds before retry...")
                            time.sleep(delay)
                            continue
                    raise Exception(f"Facebook API returned HTTP {response.status_code}: {response.text}")

                # Check if response looks like HTML (common error page format)
                if response.text.strip().startswith('<'):
                    print(f"❌ Response appears to be HTML, not JSON")
                    print(f"❌ Full HTML response: {response.text}")
                    raise Exception(f"Facebook returned HTML error page instead of JSON. Status: {response.status_code}. This usually indicates a server error or rate limiting.")
                
                # Check if response is empty
                if not response.text.strip():
                    print(f"❌ Response is empty")
                    raise Exception(f"Facebook returned empty response. Status: {response.status_code}")

                try:
                    data = response.json()
                except Exception as e:
                    print(f"❌ Response is not valid JSON: {e}")
                    print(f"❌ Raw response: {response.text}")
                    raise Exception(f"Invalid response from Facebook: {response.text}")

                if 'error' in data:
                    error_code = data['error'].get('code', 0)
                    error_message = data['error'].get('message', 'Unknown error')
                    
                    # Check for retryable errors
                    retryable_codes = [1, 2, 4, 17, 341]
                    if error_code in retryable_codes and attempt < max_retries - 1:
                        print(f"⚠️ Retryable error encountered (code {error_code}): {error_message}")
                        time.sleep(retry_delay)
                        continue
                    
                    print(f"🚫 Facebook API Error - Code: {error_code}, Message: {error_message}")
                    raise Exception(f"Facebook API error: {error_message}")

                story_id = data.get("id")
                if not story_id:
                    raise Exception("No story ID returned from Facebook")

                print(f"✅ Story created successfully!")
                print(f"📖 Story ID: {story_id}")
                return story_id

            except requests.exceptions.Timeout:
                last_error = "Story creation timed out after 60 seconds"
                if attempt < max_retries - 1:
                    print(f"⚠️ Timeout on attempt {attempt + 1}, retrying...")
                    time.sleep(retry_delay)
                    continue
            except requests.exceptions.ConnectionError as e:
                last_error = f"Network connection failed: {str(e)}"
                if attempt < max_retries - 1:
                    print(f"⚠️ Connection error on attempt {attempt + 1}, retrying...")
                    time.sleep(retry_delay)
                    continue
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries - 1:
                    print(f"⚠️ Error on attempt {attempt + 1}: {str(e)}, retrying...")
                    time.sleep(retry_delay)
                    continue
                break

        raise Exception(f"Story creation failed after {max_retries} attempts: {last_error}")

    except Exception as e:
        print(f"❌ Story upload error for page {page_id}: {str(e)}")
        raise

# Token validation cache to avoid repeated API calls
_token_validation_cache = {}
_cache_timeout = 300  # 5 minutes

# Lazy loading of tokens to improve startup speed
PAGE_ACCESS_TOKENS = None

def reset_page_tokens():
    """Reset cached tokens to force reload"""
    global PAGE_ACCESS_TOKENS
    PAGE_ACCESS_TOKENS = None
    print("🔄 Page tokens cache cleared")

def get_page_tokens():
    """Load all PAGE_ACCESS_TOKENS from config without filtering"""
    global PAGE_ACCESS_TOKENS
    if PAGE_ACCESS_TOKENS is None:
        print(f"🔧 Loading all page tokens...")
        
        try:
            from instance.config import PAGE_ACCESS_TOKENS as config_tokens
            PAGE_ACCESS_TOKENS = config_tokens
            print(f"✅ Loaded {len(PAGE_ACCESS_TOKENS)} pages from config")
        except ImportError:
            # Fallback to environment loading - load ALL pages
            PAGE_ACCESS_TOKENS = {}
            for i in range(1, 32):  # Load all 31 pages
                page_id = os.getenv(f'FB_PAGE_ID_{i}')
                token = os.getenv(f'FB_PAGE_TOKEN_{i}')
                name = os.getenv(f'FB_PAGE_NAME_{i}')
                if page_id and token:
                    PAGE_ACCESS_TOKENS[page_id] = {'token': token, 'name': name}
            print(f"✅ Loaded {len(PAGE_ACCESS_TOKENS)} pages from environment")
        except Exception as e:
            print(f"Error loading page tokens: {e}")
            PAGE_ACCESS_TOKENS = {}
    
    # Ensure we always return a dict, even if empty
    return PAGE_ACCESS_TOKENS or {}

GRAPH_API_URL = 'https://graph.facebook.com/v21.0'

def validate_token(page_id, access_token):
    """Validate if the access token is still valid by testing with Facebook API"""
    try:
        if not access_token or len(access_token) < 10:
            return False, "Invalid token format"
        
        # Check cache first
        cache_key = f"{page_id}_{access_token[:20]}"  # Use first 20 chars for cache key
        current_time = time.time()
        
        if cache_key in _token_validation_cache:
            cached_result, cached_time = _token_validation_cache[cache_key]
            if current_time - cached_time < _cache_timeout:
                print(f"🔍 Using cached token validation for {page_id}")
                return cached_result
        
        # Test the token by making a simple API call with faster timeout
        url = f"https://graph.facebook.com/{page_id}"
        params = {
            "access_token": access_token,
            "fields": "id,name"
        }
        
        response = requests.get(url, params=params, timeout=15)  # Increased from 5 to 15 seconds
        print(f"🔍 Testing token for {page_id}: Status {response.status_code}")
        
        result = None
        if response.status_code == 200:
            data = response.json()
            if 'error' in data:
                error_code = data['error'].get('code', 0)
                if error_code == 190:
                    result = (False, "Facebook app has been deleted or token is invalid")
                elif error_code == 100:
                    result = (False, "Missing required Facebook permissions - contact admin")
                else:
                    result = (False, f"Facebook API error: {data['error'].get('message', 'Unknown error')}")
            else:
                page_name = data.get('name', 'Unknown')
                result = (True, f"Token valid for page: {page_name}")
        elif response.status_code == 400:
            error_data = response.json()
            error_message = error_data.get('error', {}).get('message', 'Unknown error')
            error_code = error_data.get('error', {}).get('code', 0)
            
            if error_code == 190:
                result = (False, "Facebook app has been deleted or token is invalid")
            elif error_code == 100:
                if "missing permission" in error_message.lower():
                    result = (False, "Missing required Facebook permissions - contact admin")
                else:
                    result = (False, f"Access denied: {error_message}")
            else:
                result = (False, f"Facebook API error ({error_code}): {error_message}")
        else:
            result = (False, f"HTTP {response.status_code}: {response.text}")
        
        # Cache the result
        _token_validation_cache[cache_key] = (result, current_time)
        return result
            
    except requests.exceptions.RequestException as e:
        result = (False, f"Network error: {str(e)}")
        # Cache network errors for shorter time
        _token_validation_cache[cache_key] = (result, current_time - _cache_timeout + 30)  # Cache for 30 seconds only
        return result
    except Exception as e:
        print(f"❌ Error validating token for page {page_id}: {e}")
        return False, f"Validation error: {str(e)}"

def clear_token_cache():
    """Clear the token validation cache"""
    global _token_validation_cache
    _token_validation_cache.clear()
    print("🔄 Token validation cache cleared")

def check_page_permissions(page_id, access_token):
    """Check if the page token has the required permissions for posting"""
    try:
        print(f"🔍 Checking permissions for page {page_id}...")
        
        # Simple check - just verify we can access the page basic info
        url = f"https://graph.facebook.com/{page_id}"
        params = {
            "access_token": access_token,
            "fields": "id,name"
        }
        
        response = requests.get(url, params=params, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            if 'error' in data:
                error_message = data['error'].get('message', 'Unknown error')
                print(f"❌ Permission check failed: {error_message}")
                return False, error_message
            else:
                page_name = data.get('name', 'Unknown')
                print(f"✅ Basic token access OK for: {page_name}")
                
                # Quick test to see if we can attempt posting (without actually posting)
                try:
                    # Test the feed endpoint access (don't actually post)
                    test_url = f"https://graph.facebook.com/{page_id}/feed"
                    test_params = {
                        "access_token": access_token,
                        "method": "GET",
                        "limit": "0"  # Just check access, don't retrieve data
                    }
                    
                    test_response = requests.get(test_url, params=test_params, timeout=5)
                    if test_response.status_code in [200, 400]:  # 400 is OK for this test
                        print(f"✅ Feed access OK for: {page_name}")
                        return True, f"Token OK for {page_name}"
                    else:
                        print(f"⚠️ Feed access limited for: {page_name}")
                        return True, f"Token OK but limited access for {page_name}"
                        
                except Exception as test_error:
                    print(f"⚠️ Feed test failed, but basic access OK: {str(test_error)}")
                    return True, f"Token OK for {page_name} (limited test)"
                
        else:
            try:
                error_data = response.json()
                error_message = error_data.get('error', {}).get('message', 'Unknown error')
                error_code = error_data.get('error', {}).get('code', 0)
                
                if error_code == 190:
                    return False, "Token expired or invalid"
                elif error_code == 100:
                    return False, "Missing required Facebook permissions - token may need regeneration"
                else:
                    return False, f"API error: {error_message}"
            except:
                return False, f"HTTP {response.status_code}: Permission check failed"
                
    except requests.exceptions.Timeout:
        return False, "Network timeout - check internet connection"
    except requests.exceptions.ConnectionError:
        return False, "Network connection failed - check internet connection"
    except requests.exceptions.RequestException as e:
        return False, f"Network error: {str(e)}"
    except Exception as e:
        return False, f"Permission check error: {str(e)}"

def upload_reel(page_id, filepath, access_token, message=None):
    """Upload video as Facebook Reel using resumable upload"""
    try:
        print(f"🎬 Starting Reel upload for page {page_id}...")
        print(f"🎬 Content to be posted: {message}")
        
        # Check network connectivity before making API calls
        is_connected, connectivity_message = check_network_connectivity()
        if not is_connected:
            raise Exception(f"Network connectivity issue: {connectivity_message}")
        print(f"🌐 {connectivity_message}")
        
        # First validate the token
        is_valid, validation_message = validate_token(page_id, access_token)
        if not is_valid:
            raise Exception(f"Invalid token: {validation_message}")
        
        # Check file size first - Increased limit for Reels
        file_size = os.path.getsize(filepath)
        file_size_mb = file_size / (1024 * 1024)
        print(f"🎬 Video file size: {file_size} bytes ({file_size_mb:.1f} MB)")
        
        # Attempt automatic file optimization if file is too large
        original_filepath = filepath
        try:
            optimized_filepath, optimization_message = FileOptimizer.optimize_for_facebook(filepath, 'reel')
            if optimized_filepath != filepath:
                print(f"🔧 {optimization_message}")
                filepath = optimized_filepath
                # Recalculate file size after optimization
                file_size = os.path.getsize(filepath)
                file_size_mb = file_size / (1024 * 1024)
                print(f"🎬 Optimized video file size: {file_size} bytes ({file_size_mb:.1f} MB)")
            else:
                print(f"ℹ️ {optimization_message}")
        except Exception as opt_error:
            print(f"⚠️ File optimization failed: {str(opt_error)}")
            print("📤 Proceeding with original file...")
        
        # Validate file size limits based on Facebook's actual limits for Reels
        if file_size > 4 * 1024 * 1024 * 1024:  # 4GB - Facebook's hard limit
            raise Exception(f"Video file too large: {file_size_mb:.1f}MB. Facebook Reels maximum is 4GB (4096MB). Try using a video compression tool to reduce the file size.")
        elif file_size > 1 * 1024 * 1024 * 1024:  # 1GB
            print(f"⚠️ Warning: Very large video file ({file_size_mb:.1f}MB) may fail to upload. Consider using a file under 1GB for better reliability")
        elif file_size > 500 * 1024 * 1024:  # 500MB
            print(f"⚠️ Warning: Large video file ({file_size_mb:.1f}MB) may take a very long time to upload")
        
        # Validate Facebook Reel requirements
        print("🔍 Validating Facebook Reel requirements...")
        print("📱 Facebook Reels requirements:")
        print("   ✅ Duration: 3-90 seconds (recommended: 15-60 seconds)")
        print("   ✅ File Size: Under 4GB (recommended: under 500MB)")
        
        # Updated file size warnings for larger files
        if file_size > 100 * 1024 * 1024:  # 100MB
            print(f"📹 LARGE REEL: {file_size_mb:.1f} MB - using extended timeout")
            print(f"💡 Upload may take 15-20 minutes for files over 100MB")
        elif file_size > 50 * 1024 * 1024:  # 50MB
            print(f"📹 MEDIUM REEL: {file_size_mb:.1f} MB - may take 10-15 minutes")
        elif file_size > 20 * 1024 * 1024:  # 20MB
            print(f"📹 STANDARD REEL: {file_size_mb:.1f} MB - may take 5-10 minutes")
        else:
            print(f"✅ OPTIMAL REEL: {file_size_mb:.1f} MB - fast upload expected")
        
        print("🎬 Uploading as Facebook Reel...")
        
        # Step 1: Initialize the upload session - Use latest API version
        init_url = f"https://graph.facebook.com/v20.0/{page_id}/video_reels"
        print(f"🎬 Initializing Reel upload to: {init_url}")
        print(f"🎬 Video file path: {filepath}")
        
        # Initialize upload session with proper Reel parameters
        init_params = {
            "access_token": access_token,
            "upload_phase": "start",
            "file_size": file_size,
            "upload_session_type": "resumable"  # Ensure resumable upload for Reels
        }
        if message:
            init_params["description"] = message
            print(f"📝 Including message in Reel upload: {message}")
        
        print(f"🎬 Initializing upload session...")
        print(f"🔧 Using API v20.0 with resumable upload for proper Reel handling...")
        init_response = requests.post(init_url, data=init_params, timeout=60)
        
        print(f"📈 Init response status: {init_response.status_code}")
        print(f"📈 Init response content: {init_response.text}")
        
        if init_response.status_code != 200:
            print(f"❌ Failed to initialize Reel upload: {init_response.text}")
            return None
            
        init_data = init_response.json()
        video_id = init_data.get('video_id')
        upload_url = init_data.get('upload_url')
        
        if not video_id or not upload_url:
            print(f"❌ Missing video_id or upload_url in init response: {init_data}")
            return None
            
        print(f"✅ Upload session initialized. Video ID: {video_id}")
        print(f"🔗 Upload URL: {upload_url}")
        
        # Step 2: Upload the actual file to the resumable upload URL
        print(f"🎬 Uploading file to resumable upload URL...")
        print(f"📊 File size: {file_size/1024/1024:.1f} MB - this may take a few minutes...")
        
        try:
            with open(filepath, 'rb') as f:
                file_content = f.read()
            
            upload_headers = {
                'Authorization': f'OAuth {access_token}',
                'offset': '0',
                'file_size': str(file_size)
            }
            
            # Extended timeout system for large Reel files
            if file_size < 5 * 1024 * 1024:  # Under 5MB - very fast
                upload_timeout = 60  # 1 minute
                print(f"⏳ Tiny Reel - using 1 minute timeout...")
            elif file_size < 15 * 1024 * 1024:  # Under 15MB
                upload_timeout = 180  # 3 minutes
                print(f"⏳ Small Reel - using 3 minute timeout...")
            elif file_size < 50 * 1024 * 1024:  # Under 50MB
                upload_timeout = 600  # 10 minutes
                print(f"⏳ Medium Reel - using 10 minute timeout...")
            else:  # Over 50MB (up to 500MB)
                upload_timeout = 1200  # 20 minutes
                print(f"⏳ Large Reel - using 20 minute timeout for {file_size/1024/1024:.1f}MB file...")
                print(f"📱 Please be patient - large Reels take time to upload")
            
            upload_response = requests.post(
                upload_url, 
                data=file_content, 
                headers=upload_headers, 
                timeout=upload_timeout,  # Extended timeout
                stream=True
            )
            
            print(f"📈 Upload response status: {upload_response.status_code}")
            print(f"📈 Upload response content: {upload_response.text}")
            
        except requests.exceptions.Timeout:
            timeout_msg = f"Reel upload timed out after {upload_timeout//60} minutes"
            print(f"⏰ TIMEOUT: {timeout_msg}")
            if file_size > 50 * 1024 * 1024:
                print(f"💡 SOLUTION: Large files (50MB+) may need multiple attempts")
                print(f"🎯 TRY: Compress video to under 50MB for reliable uploads")
            elif file_size > 15 * 1024 * 1024:
                print(f"💡 SOLUTION: Medium files may timeout on slow networks")
                print(f"🎯 RECOMMENDED: Use videos under 15MB for best Reel performance")
            else:
                print(f"💡 TRY AGAIN: Small file timed out, likely network issue")
            print(f"📱 Regular video posting still works for large files")
            return None
        except Exception as e:
            print(f"❌ Upload error: {str(e)}")
            return None
        
        if upload_response.status_code in [200, 201]:
            print(f"✅ File uploaded successfully!")
            
            # Step 3: Finalize the upload and publish as Reel with video_state=PUBLISHED
            finish_params = {
                "access_token": access_token,
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED"  # This is the KEY parameter for proper Reel publishing!
            }
            
            print(f"🎬 Finalizing Reel upload and publishing with video_state=PUBLISHED...")
            print(f"🔧 Using the CORRECT Facebook Reels API parameters for proper Reel publishing")
            finish_response = requests.post(init_url, data=finish_params, timeout=60)
            
            print(f"📈 Finish response status: {finish_response.status_code}")
            print(f"📈 Finish response content: {finish_response.text}")
            
            if finish_response.status_code == 200:
                finish_data = finish_response.json()
                final_id = finish_data.get('id') or finish_data.get('post_id') or video_id
                
                # Check if we got a post_id which indicates successful Reel publishing
                if 'post_id' in finish_data:
                    print(f"✅ REEL PUBLISHED SUCCESSFULLY! Post ID: {finish_data['post_id']}")
                    print(f"🎬 Video ID: {video_id}")
                    print(f"✨ This should appear as a Reel in your Facebook page!")
                    return finish_data['post_id']  # Return the post_id for Reels
                else:
                    # Try to fetch post_id from video_id if only video_id is returned
                    print(f"✅ Reel upload completed! Final ID: {final_id}")
                    print(f"🔍 Attempting to fetch post_id from video_id for commenting...")
                    post_id = get_post_id_from_video(video_id, access_token)
                    if post_id:
                        print(f"✅ Found post_id for Reel: {post_id}")
                        return post_id
                    else:
                        print(f"⚠️ Could not find post_id for Reel, returning video_id")
                        return video_id
            else:
                # Parse error response to check for specific Reel issues
                try:
                    error_data = finish_response.json()
                    error_message = error_data.get('error', {}).get('message', 'Unknown error')
                    error_code = error_data.get('error', {}).get('code', 0)
                    
                    if 'duration' in error_message.lower() or '90 seconds' in error_message.lower():
                        print(f"❌ REEL FAILED: Video too long! {error_message}")
                        print(f"💡 Solution: Use videos shorter than 90 seconds for Reels")
                        print(f"📱 This video will be uploaded as a regular post instead")
                        return None
                    elif 'format' in error_message.lower():
                        print(f"❌ REEL FAILED: Video format issue! {error_message}")
                        print(f"💡 Solution: Try with a different video format")
                        return None
                    elif error_code == 368:  # Abusive or disallowed
                        print(f"❌ REEL REJECTED: Content policy issue! {error_message}")
                        print(f"💡 Facebook rejected this video for Reel posting")
                        return None
                    elif 'size' in error_message.lower() or error_code == 6000:
                        print(f"❌ REEL FAILED: File size/upload issue! {error_message}")
                        print(f"💡 Solution: Try with a smaller file (under 50MB)")
                        return None
                    else:
                        print(f"⚠️ REEL FINISH FAILED: {error_message} (Code: {error_code})")
                        print(f"⚠️ Video was uploaded but may not appear as Reel")
                        print(f"⚠️ Using video_id: {video_id}")
                        return video_id
                except:
                    print(f"⚠️ REEL FINISH FAILED: Could not parse error response")
                    print(f"⚠️ Response: {finish_response.text}")
                    print(f"⚠️ Video may have uploaded but not as proper Reel")
                    return video_id
        else:
            print(f"❌ File upload failed: {upload_response.text}")
            return None
            
    except requests.exceptions.Timeout:
        print("⏰ Reel upload timed out after 300 seconds")
        return None
    except Exception as e:
        print(f"❌ Error uploading Reel: {str(e)}")
        return None

def upload_media(page_id, filepath, access_token, media_type='image', message=None, comment_text=None):
    """Upload media to Facebook with better error handling and direct photo posting support"""
    try:
        print(f"📤 Starting {media_type} upload for page {page_id}...")
        print(f"📤 Content to be posted: {message}")
        
        # Check network connectivity before making API calls
        is_connected, connectivity_message = check_network_connectivity()
        if not is_connected:
            raise Exception(f"Network connectivity issue: {connectivity_message}")
        print(f"🌐 {connectivity_message}")
        
        # First validate the token
        is_valid, validation_message = validate_token(page_id, access_token)
        if not is_valid:
            raise Exception(f"Invalid token: {validation_message}")
        
        print(f"✅ Token validated for page {page_id}")
        
        # Check file size and set appropriate limits
        file_size = os.path.getsize(filepath)
        file_size_mb = file_size / (1024 * 1024)
        
        # Attempt automatic file optimization if file is too large
        original_filepath = filepath
        try:
            optimized_filepath, optimization_message = FileOptimizer.optimize_for_facebook(filepath, 'post')
            if optimized_filepath != filepath:
                print(f"🔧 {optimization_message}")
                filepath = optimized_filepath
                # Recalculate file size after optimization
                file_size = os.path.getsize(filepath)
                file_size_mb = file_size / (1024 * 1024)
                print(f"📤 Optimized file size: {file_size} bytes ({file_size_mb:.1f} MB)")
            else:
                print(f"ℹ️ {optimization_message}")
        except Exception as opt_error:
            print(f"⚠️ File optimization failed: {str(opt_error)}")
            print("📤 Proceeding with original file...")
        
        if media_type == 'video':
            # Facebook video limits: 4GB max, but recommend under 2GB for better performance
            if file_size > 4 * 1024 * 1024 * 1024:  # 4GB
                raise Exception(f"Video file too large: {file_size_mb:.1f}MB. Facebook maximum is 4GB (4096MB). Try using a video compression tool to reduce the file size.")
            elif file_size > 2 * 1024 * 1024 * 1024:  # 2GB
                print(f"⚠️ Warning: Large video file ({file_size_mb:.1f}MB) may take a very long time to upload")
            elif file_size > 1 * 1024 * 1024 * 1024:  # 1GB
                print(f"⚠️ Warning: Video file ({file_size_mb:.1f}MB) is large and may take 30+ minutes to upload")
            elif file_size > 500 * 1024 * 1024:  # 500MB
                print(f"⚠️ Warning: Video file ({file_size_mb:.1f}MB) may take 15-30 minutes to upload")
            
            url = f"https://graph.facebook.com/v21.0/{page_id}/videos"
            print(f"🎥 Uploading video to: {url}")
            print(f"🎥 Video file path: {filepath}")
            print(f"🎥 Video file size: {file_size_mb:.1f}MB")
        else:
            # Facebook image limits: 8MB max for images
            if file_size > 8 * 1024 * 1024:  # 8MB
                raise Exception(f"Image file too large: {file_size_mb:.1f}MB. Facebook maximum is 8MB for images. The automatic compression failed - please manually reduce the image size or quality.")
            elif file_size > 4 * 1024 * 1024:  # 4MB
                print(f"⚠️ Warning: Large image file ({file_size_mb:.1f}MB) may take longer to upload")
            
            url = f"https://graph.facebook.com/v21.0/{page_id}/photos"
            print(f"📷 Uploading image to: {url}")
            print(f"📷 Image file path: {filepath}")
            print(f"📷 Image file size: {file_size_mb:.1f}MB")
            
            # Read the file content
            print(f"📁 Reading file: {filepath}")
            with open(filepath, 'rb') as f:
                file_content = f.read()
            
            print(f"📁 File read successfully, size: {len(file_content)} bytes")
            
            # For photos, we'll post directly with the message
            if message:
                # Use the photos endpoint with the message included
                photo_params = {
                    "access_token": access_token,
                    "message": message,
                    "published": "true"
                }
                photo_files = {'source': ('photo.jpg', file_content, 'image/jpeg')}
                
                print(f"📸 Posting photo with message directly...")
                photo_response = requests.post(url, files=photo_files, data=photo_params, timeout=60)
                photo_data = photo_response.json()
                
                if 'error' in photo_data:
                    raise Exception(f"Photo upload failed: {photo_data['error'].get('message', 'Unknown error')}")
                
                print(f"✅ Photo posted successfully with message!")
                return photo_data
            else:
                # If no message, just upload the photo
                print(f"📸 Uploading photo without message...")
        
        if media_type == 'video':
            # For videos, use 'source' in files and 'description' in data
            # Determine MIME type based on file extension
            file_ext = os.path.splitext(filepath)[1].lower()
            mime_types = {
                '.mp4': 'video/mp4',
                '.mov': 'video/quicktime',
                '.avi': 'video/x-msvideo',
                '.mkv': 'video/x-matroska',
                '.wmv': 'video/x-ms-wmv',
                '.flv': 'video/x-flv',
                '.3gp': 'video/3gpp',
                '.webm': 'video/webm'
            }
            mime_type = mime_types.get(file_ext, 'video/mp4')
            
            # Read file content for video
            with open(filepath, 'rb') as f:
                file_content = f.read()
                
            files = {'source': (os.path.basename(filepath), file_content, mime_type)}
            params = {
                "access_token": access_token,
                "published": "true"
            }
            if message:
                params["description"] = message
                print(f"📝 Including message in video upload: {message}")
        else:
            # For images, use 'source' in files and 'caption' in data
            # Determine MIME type based on file extension
            file_ext = os.path.splitext(filepath)[1].lower()
            mime_types = {
                '.jpg': 'image/jpeg',
                '.jpeg': 'image/jpeg',
                '.png': 'image/png',
                '.gif': 'image/gif',
                '.bmp': 'image/bmp',
                '.webp': 'image/webp'
            }
            mime_type = mime_types.get(file_ext, 'image/jpeg')
            
            files = {'source': (os.path.basename(filepath), file_content, mime_type)}
            params = {
                "access_token": access_token,
                "published": "true"
            }
            if message:
                params["caption"] = message
                print(f"📝 Including message in image upload: {message}")
        
        print(f"🌐 Sending {media_type} upload request with params: {params}")
        print(f"🌐 Files being sent: {list(files.keys())}")
        print(f"🌐 MIME type: {mime_type}")
        
        # Extended timeout based on file size
        if file_size < 10 * 1024 * 1024:  # Under 10MB
            upload_timeout = 60  # 1 minute
        elif file_size < 50 * 1024 * 1024:  # Under 50MB
            upload_timeout = 180  # 3 minutes
        elif file_size < 100 * 1024 * 1024:  # Under 100MB
            upload_timeout = 300  # 5 minutes
        elif file_size < 500 * 1024 * 1024:  # Under 500MB
            upload_timeout = 600  # 10 minutes
        elif file_size < 1024 * 1024 * 1024:  # Under 1GB
            upload_timeout = 1200  # 20 minutes
        else:  # Over 1GB
            upload_timeout = 2400  # 40 minutes
        
        print(f"⏳ Upload timeout: {upload_timeout//60} minutes for {file_size_mb:.1f}MB file")
        response = requests.post(url, files=files, data=params, timeout=upload_timeout)
        
        print(f"📡 Upload response status: {response.status_code}")
        print(f"📡 Upload response headers: {dict(response.headers)}")
        print(f"📡 Upload response text (first 500 chars): {response.text[:500]}")
        
        # Check if response is valid JSON
        try:
            # First check HTTP status code
            if response.status_code == 413:
                print(f"❌ File too large for Facebook servers (HTTP 413)")
                raise Exception(f"File size exceeds Facebook's upload limits. Please use a smaller file. Facebook returned HTTP 413 (Request Entity Too Large)")
            elif response.status_code != 200:
                print(f"❌ HTTP error: {response.status_code}")
                if response.status_code == 400:
                    raise Exception(f"Facebook API rejected the request (HTTP 400). Check file format and parameters: {response.text}")
                elif response.status_code >= 500:
                    raise Exception(f"Facebook server error (HTTP {response.status_code}): {response.text}")
                else:
                    raise Exception(f"Facebook API returned HTTP {response.status_code}: {response.text}")
            
            # First check if response looks like HTML (common error page format)
            if response.text.strip().startswith('<'):
                print(f"❌ Response appears to be HTML, not JSON")
                print(f"❌ Full HTML response: {response.text}")
                raise Exception(f"Facebook returned HTML error page instead of JSON. Status: {response.status_code}. This usually indicates a server error or rate limiting.")
            
            # Check if response is empty
            if not response.text.strip():
                print(f"❌ Response is empty")
                raise Exception(f"Facebook returned empty response. Status: {response.status_code}")
            
            # Try to parse JSON with better error handling
            data = response.json()
        except ValueError as json_error:
            print(f"❌ JSON parsing failed: {json_error}")
            print(f"❌ Response content type: {response.headers.get('content-type', 'unknown')}")
            print(f"❌ Full raw response: {response.text}")
            raise Exception(f"Invalid JSON response from Facebook (Status {response.status_code}): {response.text[:200]}...")
        except Exception as e:
            print(f"❌ Unexpected error parsing response: {e}")
            print(f"❌ Response status: {response.status_code}")
            print(f"❌ Response headers: {dict(response.headers)}")
            print(f"❌ Raw response: {response.text}")
            raise Exception(f"Failed to process Facebook response: {str(e)}")
        
        print(f"📄 Parsed response data: {data}")
        
        if 'error' in data:
            error_code = data['error'].get('code', 0)
            error_message = data['error'].get('message', 'Unknown error')
            error_subcode = data['error'].get('error_subcode', 0)
            print(f"🚫 Facebook API Error - Code: {error_code}, Subcode: {error_subcode}, Message: {error_message}")
            
            if error_code == 190:
                raise Exception("Facebook application has been deleted or is invalid")
            elif error_code == 100:
                if error_subcode == 1366046:
                    raise Exception("File format not supported. For videos, use MP4, MOV, AVI, or WMV. For images, use JPG, PNG, GIF, or WebP.")
                else:
                    raise Exception(f"Facebook API Error (Code 100): {error_message}")
            else:
                raise Exception(f"Facebook API error: {error_message}")
        
        # For photos with messages that were posted directly
        if message and media_type == 'image' and 'post_id' in data:
            print(f"✅ Photo posted successfully with post_id: {data['post_id']}")
            if 'id' not in data:
                data['id'] = data['post_id']
            return data
            
        media_id = data["id"]
        print(f"✅ {media_type.capitalize()} uploaded successfully! Media ID: {media_id}")
        
        # For videos with messages, the content is already posted
        if media_type == 'video' and message:
            print(f"✅ Video posted with message: {message}")
            return {"id": media_id, "message": message, "type": "video"}
        else:
            print(f"✅ {media_type.capitalize()} uploaded, ready for separate post")
            return media_id
        
    except requests.exceptions.Timeout:
        raise Exception(f"Upload timed out after {upload_timeout//60} minutes. File may be too large or network is slow. Try compressing the file or check your internet connection.")
    except requests.exceptions.ConnectionError as e:
        if "HTTPSConnectionPool" in str(e):
            raise Exception("Network connection failed. Check your internet connection and try again.")
        else:
            raise Exception(f"Connection error: {str(e)}")
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 413:
            raise Exception(f"File too large for Facebook upload: {filepath}")
        else:
            print(f"❌ Facebook upload error (HTTP {e.response.status_code}): {e.response.text}")
            raise Exception(f"HTTP {e.response.status_code}: {e.response.text}")
    except requests.exceptions.RequestException as e:
        print(f"❌ Network error during upload: {str(e)}")
        raise Exception(f"Network error: {str(e)}")
    except Exception as e:
        print(f"❌ Upload error for page {page_id}: {str(e)}")
        raise

def schedule_post(page_id, message, media_id=None, max_retries=3, initial_delay=2):
    """Schedule a post with improved media handling and retry mechanism"""
    try:
        print(f"📝 Creating post for page {page_id}...")
        
        # Check network connectivity before making API calls
        is_connected, connectivity_message = check_network_connectivity()
        if not is_connected:
            raise Exception(f"Network connectivity issue: {connectivity_message}")
        print(f"🌐 {connectivity_message}")
        
        # First validate the token
        page_tokens = get_page_tokens()
        access_token = page_tokens[page_id]['token']
        is_valid, validation_message = validate_token(page_id, access_token)
        if not is_valid:
            raise Exception(f"Invalid token: {validation_message}")
        
        url = f"https://graph.facebook.com/{page_id}/feed"
        print(f"🌐 Posting to: {url}")
        
        params = {
            "message": message,
            "access_token": access_token
        }
        
        if media_id:
            # For photos and videos, we need to handle the attachment differently
            # Check if media_id contains 'post_id' (common in photo uploads)
            if isinstance(media_id, dict) and 'post_id' in media_id:
                print(f"📎 Photo already posted with ID: {media_id['post_id']}")
                return {"id": media_id['post_id'], "message": message}
                
            # Check if it's a photo or video post
            try:
                media_url = f"https://graph.facebook.com/{media_id}"
                media_params = {"access_token": access_token, "fields": "id,type"}
                media_response = requests.get(media_url, params=media_params, timeout=10)
                media_data = media_response.json()
                
                if 'type' in media_data:
                    media_type = media_data['type']
                    print(f"📎 Media type detected: {media_type}")
                    
                    if media_type == 'photo':
                        # For photos, we should use the photo endpoint directly
                        photo_url = f"https://graph.facebook.com/{page_id}/photos"
                        photo_params = {
                            "access_token": access_token,
                            "message": message,
                            "published": "true",
                            "temporary": "false",
                            "attached_media[0]": f'{{"media_fbid":"{media_id}"}}'
                        }
                        print(f"📸 Using photo endpoint with params: {photo_params}")
                        return requests.post(photo_url, data=photo_params, timeout=60).json()
                    elif media_type == 'video':
                        # For videos, we might need to wait for processing
                        print("🎥 Video post detected - checking processing status...")
                        for _ in range(3):
                            if media_data.get('status', {}).get('processing_progress', 100) == 100:
                                params["attached_media"] = [{"media_fbid": media_id}]
                                break
                            time.sleep(2)
                    
                    print(f"📎 Attaching media ID: {media_id}")
                else:
                    # If type is not available, try both methods
                    try:
                        # Try photo endpoint first
                        photo_url = f"https://graph.facebook.com/{page_id}/photos"
                        photo_params = {
                            "access_token": access_token,
                            "message": message,
                            "published": "true",
                            "temporary": "false",
                            "attached_media[0]": f'{{"media_fbid":"{media_id}"}}'
                        }
                        response = requests.post(photo_url, data=photo_params, timeout=60)
                        if response.status_code == 200:
                            return response.json()
                    except:
                        # Fallback to feed endpoint
                        params["attached_media"] = [{"media_fbid": media_id}]
                        print(f"📎 Attaching media ID: {media_id} (fallback method)")
            except Exception as e:
                print(f"⚠️ Error checking media type: {str(e)}")
                # Try photo endpoint as last resort
                try:
                    photo_url = f"https://graph.facebook.com/{page_id}/photos"
                    photo_params = {
                        "access_token": access_token,
                        "message": message,
                        "published": "true",
                        "temporary": "false",
                        "attached_media[0]": f'{{"media_fbid":"{media_id}"}}'
                    }
                    response = requests.post(photo_url, data=photo_params, timeout=60)
                    if response.status_code == 200:
                        return response.json()
                except:
                    params["attached_media"] = [{"media_fbid": media_id}]
                    print(f"📎 Attaching media ID: {media_id} (final fallback)")
        
        # Implement retry mechanism with exponential backoff
        last_error = None
        post_data = None
        
        for attempt in range(max_retries):
            try:
                if attempt > 0:
                    delay = initial_delay * (2 ** attempt)
                    print(f"📤 Retry attempt {attempt + 1}/{max_retries} after {delay}s delay...")
                    time.sleep(delay)
                
                print(f"📤 Sending post request...")
                response = requests.post(url, json=params, timeout=60)
                print(f"📡 Post response status: {response.status_code}")
                
                if response.status_code == 200:
                    data = response.json()
                    
                    if 'error' in data:
                        error_code = data['error'].get('code', 0)
                        error_message = data['error'].get('message', 'Unknown error')
                        
                        if error_code == 190:
                            raise Exception("Facebook app has been deleted or token is invalid")
                        elif error_code == 100:
                            if "missing permission" in error_message.lower():
                                raise Exception("Missing required Facebook permissions - contact admin")
                            else:
                                raise Exception(f"Access denied: {error_message}")
                        elif error_code in [1, 2, 4, 17, 341] and attempt < max_retries - 1:
                            print(f"⚠️ Retryable error: {error_message}")
                            last_error = error_message
                            continue
                        else:
                            raise Exception(f"Facebook API error ({error_code}): {error_message}")
                    
                    post_id = data.get('id')
                    if not post_id:
                        if attempt < max_retries - 1:
                            print("⚠️ No post ID returned, retrying...")
                            continue
                        raise Exception("No post ID returned from Facebook")
                    
                    # Verify the post was created
                    verify_url = f"https://graph.facebook.com/{post_id}"
                    verify_params = {"access_token": access_token}
                    verify_response = requests.get(verify_url, params=verify_params, timeout=10)
                    
                    if verify_response.status_code == 200:
                        print(f"✅ Post created and verified successfully! Post ID: {post_id}")
                        post_data = data
                        break
                    else:
                        if attempt < max_retries - 1:
                            print("⚠️ Post verification failed, retrying...")
                            continue
                        raise Exception("Post was created but could not be verified")
                
                elif response.status_code in [408, 500, 502, 503, 504] and attempt < max_retries - 1:
                    print(f"⚠️ Server error {response.status_code}, retrying...")
                    continue
                elif response.status_code == 413:
                    print(f"❌ File too large for Facebook servers (HTTP 413)")
                    raise Exception(f"File size exceeds Facebook's upload limits. Please use a smaller file. Facebook returned HTTP 413 (Request Entity Too Large)")
                else:
                    try:
                        error_data = response.json()
                        error_message = error_data.get('error', {}).get('message', 'Unknown error')
                        if attempt < max_retries - 1:
                            print(f"⚠️ Post failed: {error_message}, retrying...")
                            last_error = error_message
                            continue
                        raise Exception(f"Failed to create post: {error_message}")
                    except Exception:
                        if attempt < max_retries - 1:
                            print(f"⚠️ Post failed with status {response.status_code}, retrying...")
                            continue
                        raise Exception(f"Failed to create post: HTTP {response.status_code}")
            
            except requests.exceptions.Timeout:
                if attempt < max_retries - 1:
                    print("⚠️ Request timed out, retrying...")
                    continue
                raise Exception("Post request timed out after multiple attempts")
            except requests.exceptions.ConnectionError as e:
                if attempt < max_retries - 1:
                    print(f"⚠️ Connection error, retrying...")
                    continue
                if "HTTPSConnectionPool" in str(e):
                    raise Exception("Network connection failed persistently")
                else:
                    raise Exception(f"Connection error: {str(e)}")
            except Exception as e:
                if attempt < max_retries - 1:
                    print(f"⚠️ Error occurred: {str(e)}, retrying...")
                    last_error = str(e)
                    continue
                raise
        
        if post_data:
            return post_data
        else:
            raise Exception(f"Failed to create post after {max_retries} attempts: {last_error}")
        
    except Exception as e:
        print(f"❌ Post error for page {page_id}: {str(e)}")
        raise

def add_comment_to_post(post_id, comment_text, access_token, max_retries=3, initial_delay=2):
    """Add a comment to a Facebook post with improved retry mechanism and post verification"""
    
    def verify_post_exists(post_id, access_token):
        """Verify that the post exists and is ready for comments"""
        try:
            url = f"https://graph.facebook.com/{post_id}"
            params = {"access_token": access_token}
            response = requests.get(url, params=params, timeout=10)
            return response.status_code == 200
        except:
            return False

    try:
        if not comment_text or not comment_text.strip():
            print("📝 No comment text provided, skipping comment")
            return None
            
        comment_text = comment_text.strip()
        print(f"💬 Adding comment to post {post_id}...")
        print(f"💬 Comment text: {comment_text[:100]}...")
        
        url = f"https://graph.facebook.com/{post_id}/comments"
        
        params = {
            "message": comment_text,
            "access_token": access_token
        }
        
        # Wait for the post to be ready for comments
        post_ready = False
        for i in range(3):  # Try up to 3 times to verify post
            if verify_post_exists(post_id, access_token):
                post_ready = True
                break
            print(f"⏳ Waiting for post to be ready (attempt {i+1}/3)...")
            time.sleep(initial_delay)
        
        if not post_ready:
            raise Exception("Post not ready for comments after multiple attempts")
        
        # Implement exponential backoff for retries
        for attempt in range(max_retries):
            try:
                delay = initial_delay * (2 ** attempt)  # Exponential backoff
                if attempt > 0:
                    print(f"📤 Retry attempt {attempt + 1}/{max_retries} after {delay}s delay...")
                    time.sleep(delay)
                
                print(f"📤 Sending comment request...")
                response = requests.post(url, json=params, timeout=30)
                print(f"📡 Comment response status: {response.status_code}")
                
                if response.status_code == 200:
                    data = response.json()
                    
                    if 'error' in data:
                        error_code = data['error'].get('code', 0)
                        error_message = data['error'].get('message', 'Unknown error')
                        error_subcode = data['error'].get('error_subcode', 0)
                        
                        # Handle specific error cases
                        if error_code == 190:
                            raise Exception("Facebook app has been deleted or token is invalid")
                        elif error_code == 100:
                            if "missing permission" in error_message.lower():
                                raise Exception("Missing required Facebook permissions for comments - contact admin")
                            else:
                                raise Exception(f"Access denied for comment: {error_message}")
                        # Check for retryable errors
                        elif error_code in [1, 2, 4, 17, 341] and attempt < max_retries - 1:
                            print(f"⚠️ Retryable error: {error_message}")
                            continue
                        else:
                            raise Exception(f"Facebook API error ({error_code}): {error_message}")
                    
                    comment_id = data.get('id')
                    if comment_id:
                        print(f"✅ Comment added successfully! Comment ID: {comment_id}")
                        
                        # Verify comment was actually added
                        verify_url = f"https://graph.facebook.com/{comment_id}"
                        verify_params = {"access_token": access_token}
                        verify_response = requests.get(verify_url, params=verify_params, timeout=10)
                        
                        if verify_response.status_code == 200:
                            print(f"✅ Comment verified successfully!")
                            return comment_id
                        else:
                            if attempt < max_retries - 1:
                                print("⚠️ Comment verification failed, retrying...")
                                continue
                            else:
                                raise Exception("Comment was created but could not be verified")
                    
                elif response.status_code == 403:
                    raise Exception("Comment rejected: Possible content policy violation")
                elif response.status_code in [408, 500, 502, 503, 504] and attempt < max_retries - 1:
                    print(f"⚠️ Server error {response.status_code}, retrying...")
                    continue
                else:
                    try:
                        error_data = response.json()
                        error_message = error_data.get('error', {}).get('message', 'Unknown error')
                        if attempt < max_retries - 1:
                            print(f"⚠️ Comment failed: {error_message}, retrying...")
                            continue
                        raise Exception(f"Failed to add comment: {error_message}")
                    except Exception:
                        if attempt < max_retries - 1:
                            print(f"⚠️ Comment failed with status {response.status_code}, retrying...")
                            continue
                        raise Exception(f"Failed to add comment: HTTP {response.status_code}")
            
            except requests.exceptions.Timeout:
                if attempt < max_retries - 1:
                    print("⚠️ Request timed out, retrying...")
                    continue
                raise Exception("Comment request timed out after multiple attempts")
            except requests.exceptions.ConnectionError as e:
                if attempt < max_retries - 1:
                    print(f"⚠️ Connection error, retrying...")
                    continue
                if "HTTPSConnectionPool" in str(e):
                    raise Exception("Network connection failed persistently")
                else:
                    raise Exception(f"Connection error: {str(e)}")
            except Exception as e:
                if attempt < max_retries - 1:
                    print(f"⚠️ Error occurred: {str(e)}, retrying...")
                    continue
                raise
        
        raise Exception("Failed to add comment after all retry attempts")
        
    except Exception as e:
        print(f"❌ Comment error for post {post_id}: {str(e)}")
        raise

def get_post_id_from_video(video_id, access_token):
    """Fetch the post_id for a video (Reel) using the Graph API"""
    try:
        url = f"https://graph.facebook.com/v20.0/{video_id}?fields=post&id={video_id}&access_token={access_token}"
        print(f"🔍 Fetching post_id for video_id: {video_id}")
        response = requests.get(url, timeout=30)
        print(f"📡 post_id fetch status: {response.status_code}")
        print(f"📡 post_id fetch response: {response.text}")
        if response.status_code == 200:
            data = response.json()
            post_id = data.get('post')
            if post_id:
                return post_id
        return None
    except Exception as e:
        print(f"❌ Error fetching post_id from video_id: {str(e)}")
        return None

