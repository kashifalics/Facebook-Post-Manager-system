import os
import time
import requests
from datetime import datetime
from flask import Blueprint, current_app, render_template, request, redirect, url_for, flash, jsonify
from werkzeug.utils import secure_filename
from .models import ScheduledPostBatch, ScheduledPost, PageAddress
from .db import db
from .facebook_api import get_page_tokens, schedule_post, upload_media, add_comment_to_post, upload_reel
import shutil
from app.token_alert import check_facebook_token_expiry

# Global variable to track Reel statuses for real-time updates
reel_status_tracker = {}
import re

# Global variable to track Story statuses for real-time updates
story_status_tracker = {}

# Global error handler for AJAX requests
def handle_ajax_error(error, page_name="Unknown"):
    """Handle errors and return JSON response for AJAX requests"""
    error_msg = str(error)
    print(f"❌ GLOBAL ERROR HANDLER: {error_msg}")
    
    return jsonify({
        'success': False,
        'message': 'An error occurred during posting',
        'page_name': page_name,
        'error': error_msg
    }), 500

bp = Blueprint('main', __name__)

def get_all_page_addresses():
    """Get all page addresses from database"""
    addresses = {}
    try:
        page_addresses = PageAddress.query.all()
        print(f"📋 Loading {len(page_addresses)} permanent addresses from database...")
        
        for addr in page_addresses:
            addresses[addr.page_id] = addr.address
            print(f"📍 Loaded address for {addr.page_name} ({addr.page_id}): {addr.address[:50]}...")
        
        print(f"✅ Successfully loaded {len(addresses)} addresses from database")
    except Exception as e:
        print(f"❌ Error fetching page addresses: {e}")
        addresses = {}
    
    return addresses

@bp.route('/', methods=['GET', 'POST'])
def post_to_pages_route():
    """Handle both GET (show form) and POST (process posts) requests"""
    
    # Get pages for display
    pages = []
    page_tokens = get_page_tokens()
    permanent_addresses = get_all_page_addresses()
    
    print(f"🔍 Processing {len(page_tokens)} pages from tokens...")
    
    for page_id, token_info in page_tokens.items():
        try:
            page_name = token_info.get('name', f'Page {page_id}')
            address = permanent_addresses.get(page_id, '')
            
            if not address:
                print(f"ℹ️ Page {page_name} has no permanent address")
            
            pages.append({
                'page_id': page_id,
                'page_name': page_name,
                'address': address
            })
        except Exception as e:
            print(f"❌ Error processing page {page_id}: {e}")
    
    print(f"📋 Successfully processed {len(pages)} pages")
        
    if request.method == 'POST':
        # Check if this is an AJAX request
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.content_type == 'application/json'
        
        try:
            # Validate form data
            default_message = request.form.get('default_message', '').strip()
            comment_text = request.form.get('comment_text', '').strip()  # Get comment text
            post_as_reel = request.form.get('post_as_reel') == '1'  # Check if Reel checkbox is checked
            post_as_story = request.form.get('post_as_story') == '1'  # Check if Story checkbox is checked
            reel_only = request.form.get('reel_only') == '1'  # Check if Reel Only checkbox is checked
            print(f"🎬 REEL CHECKBOX DEBUG: post_as_reel value = {request.form.get('post_as_reel')}, interpreted as = {post_as_reel}")
            print(f"📖 STORY CHECKBOX DEBUG: post_as_story value = {request.form.get('post_as_story')}, interpreted as = {post_as_story}")
            
            if not default_message:
                if is_ajax:
                    return jsonify({'success': False, 'error': 'Message is required'})
                else:
                    flash('❌ Message is required for posting', 'error')
                    return render_template('schedule_post.html', pages=pages)
            
            print(f"📝 Post message: {default_message[:100]}...")
            if comment_text:
                print(f"💬 Comment text: {comment_text[:100]}...")
            else:
                print("💬 No comment text provided")
            
            # Validate media file
            media_file = request.files.get("default_media")
            if not media_file or not media_file.filename:
                if is_ajax:
                    return jsonify({'success': False, 'error': 'Please select a media file'})
                else:
                    flash('Please select a media file', 'error')
                    return render_template('schedule_post.html', pages=pages)
            
            # Check file extension and size
            file_extension = media_file.filename.lower()
            if not (file_extension.endswith(('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv', '.3gp', '.webm'))):
                if is_ajax:
                    return jsonify({'success': False, 'error': 'Unsupported file format. Please use JPG, PNG, GIF, BMP, WebP for images or MP4, MOV, AVI, MKV, WMV, FLV, 3GP, WebM for videos.'})
                else:
                    flash('Unsupported file format. Please use JPG, PNG, GIF, BMP, WebP for images or MP4, MOV, AVI, MKV, WMV, FLV, 3GP, WebM for videos.', 'error')
                    return render_template('schedule_post.html', pages=pages)
            
            # Check if it's a video or image
            is_video = file_extension.endswith(('.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv', '.3gp', '.webm'))
            
            # Save media file temporarily
            temp_upload_folder = os.path.join(current_app.instance_path, 'temp_uploads')
            os.makedirs(temp_upload_folder, exist_ok=True)
            
            unique_timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S%f')[:-3]
            temp_filename = f"temp_{unique_timestamp}_{secure_filename(media_file.filename)}"
            temp_filepath = os.path.join(temp_upload_folder, temp_filename)
            
            try:
                media_file.save(temp_filepath)
                print(f"💾 Saved media file: {temp_filepath}")
                
                # Check file size
                file_size = os.path.getsize(temp_filepath)
                file_size_mb = file_size / (1024 * 1024)
                
                # Check for 500MB limit - if exceeded, don't store in database
                skip_database_storage = file_size > 500 * 1024 * 1024  # 500MB
                if skip_database_storage:
                    print(f"⚠️ Large file detected ({file_size_mb:.1f}MB > 500MB) - will skip database storage")
                    if not is_ajax:
                        flash(f'Warning: Large file ({file_size_mb:.1f}MB) detected. Post will be processed but not stored in database to save space.', 'warning')
                
                if is_video:
                    if file_size > 4 * 1024 * 1024 * 1024:  # 4GB
                        os.remove(temp_filepath)
                        if is_ajax:
                            return jsonify({'success': False, 'error': f'Video file too large: {file_size_mb:.1f}MB. Maximum allowed is 4GB.'})
                        else:
                            flash(f'Video file too large: {file_size_mb:.1f}MB. Maximum allowed is 4GB.', 'error')
                            return render_template('schedule_post.html', pages=pages)
                    elif file_size > 2 * 1024 * 1024 * 1024:  # 2GB
                        if not is_ajax:
                            flash(f'Warning: Large video file ({file_size_mb:.1f}MB) may take longer to upload. Consider using a smaller file for better performance.', 'warning')
                else:
                    if file_size > 10 * 1024 * 1024:  # 10MB
                        os.remove(temp_filepath)
                        if is_ajax:
                            return jsonify({'success': False, 'error': f'Image file too large: {file_size_mb:.1f}MB. Maximum allowed is 10MB.'})
                        else:
                            flash(f'Image file too large: {file_size_mb:.1f}MB. Maximum allowed is 10MB.', 'error')
                            return render_template('schedule_post.html', pages=pages)
                
                print(f"📁 File size: {file_size_mb:.1f}MB")
                
            except Exception as e:
                if is_ajax:
                    return jsonify({'success': False, 'error': f'Error saving media file: {str(e)}'})
                else:
                    flash(f'Error saving media file: {str(e)}', 'error')
                    return render_template('schedule_post.html', pages=pages)
            
            # Check if any pages are selected
            selected_pages = []
            for page in pages:
                checkbox_name = f"select_{page['page_id']}"
                if request.form.get(checkbox_name) == 'on':
                    selected_pages.append(page)
            
            if not selected_pages:
                if is_ajax:
                    return jsonify({'success': False, 'error': 'Please select at least one page to post to'})
                else:
                    flash('❌ Please select at least one page to post to', 'error')
                    return render_template('schedule_post.html', pages=pages)
            
            print(f"✅ Validation passed: Message={len(default_message)} chars, Media={media_file.filename}, Pages={len(selected_pages)}")
            
            # Create batch for tracking results
            batch = ScheduledPostBatch()
            db.session.add(batch)
            db.session.flush()  # get batch.id
            batch.total_selected_pages = len(selected_pages)
            db.session.commit()
            
        except Exception as e:
            print(f"Database error creating batch: {e}")
            if is_ajax:
                return jsonify({'success': False, 'error': 'Database connection error. Please try again.'})
            else:
                flash('Database connection error. Please try again.', 'error')
                return render_template('schedule_post.html', pages=pages)

        # Handle permanent address updates
        print(f"🔧 Processing permanent address updates for {len(pages)} pages...")
        for page in pages:
            page_id = page['page_id']
            perm_addr_key = f"permanent_address_{page_id}"
            if perm_addr_key in request.form:
                new_addr = request.form[perm_addr_key].strip()
                if new_addr:
                    page_name = page['page_name']
                    print(f"💾 Saving permanent address for {page_name} ({page_id}): {new_addr[:50]}...")
                    
                    try:
                        page_addr = PageAddress.query.filter_by(page_id=page_id).first()
                        if page_addr:
                            page_addr.address = new_addr
                            page_addr.page_name = page_name
                            page_addr.updated_at = datetime.utcnow()
                            print(f"✅ Updated existing address for {page_name}")
                        else:
                            page_addr = PageAddress(page_id=page_id, page_name=page_name, address=new_addr)
                            db.session.add(page_addr)
                            print(f"✅ Created new address record for {page_name}")
                        
                        db.session.commit()
                        print(f"💾 Successfully saved address to database for {page_name}")
                    except Exception as e:
                        print(f"❌ Error saving address for {page_name}: {e}")
                        db.session.rollback()
                else:
                    print(f"⚠️ Empty address provided for {page['page_name']} - skipping")
            else:
                print(f"ℹ️ No address update for {page['page_name']} (key not found: {perm_addr_key})")
        
        print(f"✅ Address processing completed")

        # For AJAX requests, process only the first selected page and return result
        if is_ajax:
            try:
                # Get the first selected page (AJAX processes one at a time)
                selected_page_ids = request.form.getlist('selected_pages')
                if not selected_page_ids:
                    return jsonify({'success': False, 'error': 'No pages selected'})
                
                page_id = selected_page_ids[0]
                page = next((p for p in selected_pages if p['page_id'] == page_id), None)
                
                if not page:
                    return jsonify({'success': False, 'error': f'Page {page_id} not found'})
                
                # Process address replacement
                final_address = page.get('address', '')
                
                # Replace {Address} in message
                import re
                def replace_address_placeholder(match):
                    placeholder = match.group(1).strip().lower()
                    if placeholder == 'address':
                        return final_address or ''
                    return match.group(1).strip()
                
                full_message = re.sub(r'\{([^{}]+)\}', replace_address_placeholder, default_message)
                
                print(f"📝 Final message: {full_message[:100]}...")
                print(f"🏠 Address used: {final_address[:50] if final_address else 'None'}...")
                
                # Get access token (validation will be done in upload_media)
                access_token = page_tokens[page['page_id']]['token']
                
                # Copy media file for this page
                page_filename = f"{page['page_id']}_{unique_timestamp}_{secure_filename(media_file.filename)}"
                page_filepath = os.path.join(temp_upload_folder, page_filename)
                shutil.copy2(temp_filepath, page_filepath)
                
                # Upload media to Facebook
                print(f"📤 Uploading media to Facebook...")
                upload_result = upload_media(page['page_id'], page_filepath, access_token, media_type='video' if is_video else 'image', message=full_message)
                
                # Check if upload was successful
                if not upload_result:
                    raise Exception("Failed to upload media to Facebook")
                
                # For videos with messages, the content is already posted
                if is_video and full_message and isinstance(upload_result, dict) and upload_result.get('type') == 'video':
                    print(f"✅ Video posted successfully with message")
                    print(f"📐 REGULAR VIDEO POST: Maintains original landscape aspect ratio")
                    status = 'posted'
                    error_message = None
                    post_id = upload_result.get('id')
                else:
                    # For images or videos without messages, create a separate post
                    print(f"✅ Media uploaded: ID = {upload_result}")
                    
                    # Create Facebook post
                    print(f"📤 Creating Facebook post...")
                    if is_video:
                        print(f"📐 REGULAR VIDEO POST: Will maintain original landscape aspect ratio")
                    post_result = schedule_post(page['page_id'], full_message, upload_result)
                    
                    if post_result and 'id' in post_result:
                        status = 'posted'
                        post_id = post_result['id']
                        print(f"✅ POST SUCCESSFUL: {post_id}")
                        if is_video:
                            print(f"📐 Regular video posted - keeps original dimensions like your screenshot")
                    else:
                        raise Exception(f"Failed to create post: {post_result}")
                
                # 🎬 AUTOMATIC REEL POSTING: If this is a video AND checkbox is checked, also post as Reel
                if is_video and status == 'posted' and post_as_reel:
                    try:
                        print(f"\n🎬 AUTO-POSTING VIDEO AS REEL (Checkbox enabled)...")
                        print(f"📁 Video file: {page_filepath}")
                        print(f"📝 Reel message: {full_message}")
                        print(f"📱 DUAL POSTING: Regular video (landscape) + Reel (mobile optimized)")
                        print(f"📐 Regular video maintains original aspect ratio, Reel optimized for mobile")
                        # Initialize Reel status tracker
                        if batch.id not in reel_status_tracker:
                            reel_status_tracker[batch.id] = {}
                        reel_status_tracker[batch.id][page['page_id']] = {
                            'status': 'uploading',
                            'message': 'Uploading Reel...',
                            'page_name': page['page_name']
                        }
                        # Upload video as Reel using the dedicated upload_reel function
                        reel_id = upload_reel(page['page_id'], page_filepath, access_token, message=full_message)
                        if reel_id:
                            print(f"✅ REEL POSTED SUCCESSFULLY! ID: {reel_id}")
                            reel_status_tracker[batch.id][page['page_id']] = {
                                'status': 'posted',
                                'message': f'🎬 Reel Posted Successfully',
                                'reel_id': reel_id,
                                'page_name': page['page_name']
                            }
                        else:
                            print(f"❌ Reel posting failed")
                            reel_status_tracker[batch.id][page['page_id']] = {
                                'status': 'failed',
                                'message': '❌ Reel Upload Failed',
                                'error': 'Upload failed - see console for details',
                                'page_name': page['page_name']
                            }
                    except Exception as reel_ex:
                        reel_error_msg = str(reel_ex)
                        print(f"❌ Reel posting error: {reel_error_msg}")
                        if batch.id not in reel_status_tracker:
                            reel_status_tracker[batch.id] = {}
                        reel_status_tracker[batch.id][page['page_id']] = {
                            'status': 'failed',
                            'message': '❌ Reel Error',
                            'error': reel_error_msg[:50] + '...' if len(reel_error_msg) > 50 else reel_error_msg,
                            'page_name': page['page_name']
                        }
                elif is_video and not post_as_reel:
                    print(f"⏭️ Skipping Reel posting (checkbox not checked)")
                    if batch.id not in reel_status_tracker:
                        reel_status_tracker[batch.id] = {}
                    reel_status_tracker[batch.id][page['page_id']] = {
                        'status': 'skipped',
                        'message': '⏭️ Reel Skipped',
                        'page_name': page['page_name']
                    }

                    # 📖 STORY POSTING: If story checkbox is checked and post was successful, post as Story
                    if status == 'posted' and post_as_story:
                        try:
                            print(f"\n📖 AUTO-POSTING AS STORY (Checkbox enabled)...")
                            print(f"📁 File: {page_filepath}")
                            print(f"📝 Story message: {full_message}")
                            from .facebook_api import upload_story
                            # Initialize Story status tracker
                            if batch.id not in story_status_tracker:
                                story_status_tracker[batch.id] = {}
                            story_status_tracker[batch.id][page['page_id']] = {
                                'status': 'uploading',
                                'message': 'Uploading Story...',
                                'page_name': page['page_name']
                            }
                            story_id = upload_story(page['page_id'], page_filepath, access_token, message=full_message)
                            if story_id:
                                print(f"✅ STORY POSTED SUCCESSFULLY! ID: {story_id}")
                                story_status_tracker[batch.id][page['page_id']] = {
                                    'status': 'posted',
                                    'message': '📖 Story Posted Successfully',
                                    'story_id': story_id,
                                    'page_name': page['page_name']
                                }
                            else:
                                print(f"❌ Story posting failed")
                                story_status_tracker[batch.id][page['page_id']] = {
                                    'status': 'failed',
                                    'message': '❌ Story Upload Failed',
                                    'error': 'Upload failed - see console for details',
                                    'page_name': page['page_name']
                                }
                        except Exception as story_ex:
                            print(f"❌ Story posting error: {str(story_ex)}")
                            if batch.id not in story_status_tracker:
                                story_status_tracker[batch.id] = {}
                            story_status_tracker[batch.id][page['page_id']] = {
                                'status': 'failed',
                                'message': '❌ Story Error',
                                'error': str(story_ex)[:50] + '...' if len(str(story_ex)) > 50 else str(story_ex),
                                'page_name': page['page_name']
                            }                # Add comment if comment text is provided
                comment_id = None
                comment_status = 'none'
                comment_error = None
                final_comment = None
                
                if comment_text and status == 'posted' and post_id:
                    try:
                        # If post_id is a media/video ID, fetch the real post ID
                        if is_video and post_id and not str(post_id).startswith(str(page['page_id'])):
                            from .facebook_api import get_post_id_from_video
                            real_post_id = get_post_id_from_video(post_id, access_token)
                            print(f"🔍 Fetched real post_id for comment: {real_post_id}")
                            if real_post_id:
                                post_id = real_post_id
                        print(f"💬 Attempting to add comment to post_id: {post_id}")
                        # Process address replacement in comment
                        def replace_comment_address_placeholder(match):
                            placeholder = match.group(1).strip().lower()
                            if placeholder == 'address':
                                return final_address or ''
                            return match.group(1).strip()
                        final_comment = re.sub(r'\{([^{}]+)\}', replace_comment_address_placeholder, comment_text)
                        print(f"💬 Adding comment: {final_comment[:100]}...")
                        comment_id = add_comment_to_post(post_id, final_comment, access_token)
                        if comment_id:
                            comment_status = 'posted'
                            print(f"✅ Comment added successfully!")
                        else:
                            comment_status = 'failed'
                            comment_error = "Failed to add comment"
                    except Exception as comment_err:
                        comment_status = 'failed'
                        comment_error = str(comment_err)
                        print(f"❌ Comment failed for post_id {post_id}: {comment_error}")
                        # Don't fail the whole post if comment fails
                
                # Save result to database (with error handling) - Skip for large files
                try:
                    # Check file size again to determine if we should skip database storage
                    file_size = os.path.getsize(temp_filepath)
                    skip_db_storage = file_size > 500 * 1024 * 1024  # 500MB
                    
                    if skip_db_storage:
                        print(f"⚠️ Skipping database storage for large file ({file_size / (1024 * 1024):.1f}MB > 500MB)")
                    else:
                        # Determine media type based on file extension
                        file_extension = media_file.filename.lower()
                        if file_extension.endswith(('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp')):
                            media_type = 'image'
                        elif file_extension.endswith(('.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv', '.3gp', '.webm')):
                            media_type = 'video'
                        else:
                            media_type = 'unknown'
                        
                        post_record = ScheduledPost(
                            batch_id=batch.id,
                            page_id=page['page_id'],
                            text=full_message,
                            media_type=media_type,
                            media_filename=media_file.filename,
                            status=status,
                            error_message=error_message,
                            comment_text=final_comment,
                            comment_id=comment_id,
                            comment_status=comment_status,
                            comment_error=comment_error,
                            created_at=datetime.utcnow()
                        )
                        db.session.add(post_record)
                        db.session.commit()
                        print(f"💾 Saved result to database")
                except Exception as db_error:
                    print(f"❌ Database error (but post was successful): {db_error}")
                    # Don't fail the entire request if database save fails
                
                # Clean up temp file
                try:
                    if os.path.exists(temp_filepath):
                        os.remove(temp_filepath)
                        print(f"🗑️ Cleaned up temp file")
                except:
                    pass
                
                return jsonify({
                    'success': True,
                    'message': full_message,
                    'page_name': page['page_name'],
                    'status': status,
                    'error': error_message,
                    'comment_text': final_comment,
                    'comment_status': comment_status,
                    'comment_error': comment_error
                })
                
            except Exception as e:
                error_msg = str(e)
                print(f"❌ POSTING ERROR: {error_msg}")
                
                # Create user-friendly error message for common issues
                user_friendly_error = error_msg
                if "413" in error_msg or "Payload Too Large" in error_msg:
                    user_friendly_error = "❌ File too large for Facebook upload. Please use a smaller file (under 500MB for videos, under 8MB for images)."
                elif "file too large" in error_msg.lower():
                    user_friendly_error = f"❌ {error_msg} Please compress your file and try again."
                elif "network connectivity" in error_msg.lower():
                    user_friendly_error = "❌ Network connection issue. Please check your internet connection and try again."
                elif "invalid token" in error_msg.lower():
                    user_friendly_error = "❌ Facebook access token expired or invalid. Please reconnect your Facebook account."
                elif "missing permission" in error_msg.lower():
                    user_friendly_error = "❌ Missing Facebook permissions. Please reconnect your account with proper permissions."
                elif "unsupported file format" in error_msg.lower():
                    user_friendly_error = f"❌ {error_msg}"
                elif "facebook returned empty response" in error_msg.lower():
                    if "413" in error_msg:
                        user_friendly_error = "❌ File too large for Facebook. Please use a smaller file and try again."
                    else:
                        user_friendly_error = "❌ Facebook server error. Please try again in a few minutes."
                
                # Save error to database (with error handling) - Skip for large files
                try:
                    # Check file size to determine if we should skip database storage
                    file_size = os.path.getsize(temp_filepath)
                    skip_db_storage = file_size > 500 * 1024 * 1024  # 500MB
                    
                    if skip_db_storage:
                        print(f"⚠️ Skipping database storage for large file error ({file_size / (1024 * 1024):.1f}MB > 500MB)")
                    else:
                        post_record = ScheduledPost(
                            batch_id=batch.id,
                            page_id=page['page_id'],
                            text=full_message if 'full_message' in locals() else default_message,
                            media_type='video' if is_video else 'image',
                            media_filename=media_file.filename,
                            status='failed',
                            error_message=user_friendly_error,  # Use user-friendly error message
                            comment_text=comment_text if comment_text else None,
                            comment_status='none',
                            comment_error=None,
                            created_at=datetime.utcnow()
                        )
                        db.session.add(post_record)
                        db.session.commit()
                except Exception as db_error:
                    print(f"❌ Database error (could not save error): {db_error}")
                    # Continue even if database save fails
                
                return jsonify({
                    'success': False,
                    'message': full_message if 'full_message' in locals() else default_message,
                    'page_name': page['page_name'],
                    'error': user_friendly_error  # Return user-friendly error message
                })
        
        # For regular form submissions, process all pages and redirect
        print(f"🚀 Starting DIRECT posting process for {len(selected_pages)} pages...")
        
        # Post to each page immediately (only once per page)
        posting_results = []
        
        for index, page in enumerate(selected_pages, 1):
            print(f"\n{'='*60}")
            print(f"🚀 POSTING TO PAGE {index}/{len(selected_pages)}: {page['page_name']}")
            print(f"{'='*60}")

            result = {
                'page_id': page['page_id'],
                'page_name': page['page_name'],
                'status': 'failed',
                'message': default_message,
                'error': 'Unknown error'
            }

            try:
                # Process address replacement
                final_address = page.get('address', '')

                # Replace {Address} in message
                import re
                def replace_address_placeholder(match):
                    placeholder = match.group(1).strip().lower()
                    if placeholder == 'address':
                        return final_address or ''
                    return match.group(1).strip()

                full_message = re.sub(r'\{([^{}]+)\}', replace_address_placeholder, default_message)
                result['message'] = full_message

                print(f"📝 Final message: {full_message[:100]}...")
                print(f"🏠 Address used: {final_address[:50] if final_address else 'None'}...")

                # Get access token (validation will be done in upload_media)
                access_token = page_tokens[page['page_id']]['token']

                # Copy media file for this page
                page_filename = f"{page['page_id']}_{unique_timestamp}_{secure_filename(media_file.filename)}"
                page_filepath = os.path.join(temp_upload_folder, page_filename)
                shutil.copy2(temp_filepath, page_filepath)

                if reel_only and is_video:
                    # Only post as Reel, skip regular post
                    print(f"🟢 Reel Only selected: Posting ONLY as Reel for {page['page_name']}")
                    reel_id = upload_reel(page['page_id'], page_filepath, access_token, message=full_message)
                    if reel_id:
                        print(f"✅ REEL POSTED SUCCESSFULLY! ID: {reel_id}")
                        result['status'] = 'posted'
                        result['reel_id'] = reel_id
                        # Add comment to Reel if provided
                        if comment_text:
                            def replace_comment_address_placeholder(match):
                                placeholder = match.group(1).strip().lower()
                                if placeholder == 'address':
                                    return final_address or ''
                                return match.group(1).strip()
                            final_comment = re.sub(r'\{([^{}]+)\}', replace_comment_address_placeholder, comment_text)
                            result['comment_text'] = final_comment
                            print(f"💬 Adding comment to Reel: {final_comment[:100]}...")
                            comment_id = add_comment_to_post(reel_id, final_comment, access_token)
                            if comment_id:
                                result['comment_id'] = comment_id
                                result['comment_status'] = 'posted'
                                print(f"✅ Comment added to Reel!")
                            else:
                                result['comment_status'] = 'failed'
                                result['comment_error'] = "Failed to add comment to Reel"
                    else:
                        print(f"❌ Reel posting failed for {page['page_name']}")
                        result['status'] = 'failed'
                        result['error'] = 'Reel upload failed'
                else:
                    # Regular logic (post as regular post, and optionally as Reel)
                    upload_result = upload_media(page['page_id'], page_filepath, access_token, media_type='video' if is_video else 'image', message=full_message)
                    if not upload_result:
                        raise Exception("Failed to upload media to Facebook")
                    if is_video and full_message and isinstance(upload_result, dict) and upload_result.get('type') == 'video':
                        print(f"✅ Video posted successfully with message")
                        result['status'] = 'posted'
                        post_id = upload_result.get('id')
                    else:
                        print(f"✅ Media uploaded: ID = {upload_result}")
                        post_result = schedule_post(page['page_id'], full_message, upload_result)
                        if post_result and 'id' in post_result:
                            result['status'] = 'posted'
                            post_id = post_result['id']
                            print(f"✅ POST SUCCESSFUL: {post_id}")
                        else:
                            raise Exception(f"Failed to create post: {post_result}")
                    # 🎬 AUTOMATIC REEL POSTING: If this is a video AND checkbox is checked, also post as Reel
                    if is_video and result['status'] == 'posted' and post_as_reel:
                        try:
                            print(f"\n🎬 AUTO-POSTING VIDEO AS REEL FOR {page['page_name']} (Checkbox enabled)...")
                            print(f"📁 Video file: {page_filepath}")
                            print(f"📝 Reel message: {full_message}")
                            if batch.id not in reel_status_tracker:
                                reel_status_tracker[batch.id] = {}
                            reel_status_tracker[batch.id][page['page_id']] = {
                                'status': 'uploading',
                                'message': 'Uploading Reel...',
                                'page_name': page['page_name']
                            }
                            reel_id = upload_reel(page['page_id'], page_filepath, access_token, message=full_message)
                            if reel_id:
                                print(f"✅ REEL POSTED SUCCESSFULLY! ID: {reel_id}")
                                reel_status_tracker[batch.id][page['page_id']] = {
                                    'status': 'posted',
                                    'message': f'🎬 Reel Posted',
                                    'reel_id': reel_id,
                                    'page_name': page['page_name']
                                }
                            else:
                                print(f"❌ Reel posting failed for {page['page_name']}")
                                reel_status_tracker[batch.id][page['page_id']] = {
                                    'status': 'failed',
                                    'message': '❌ Reel Failed',
                                    'error': 'Upload failed',
                                    'page_name': page['page_name']
                                }
                        except Exception as reel_ex:
                            reel_error_msg = str(reel_ex)
                            print(f"❌ Reel posting error for {page['page_name']}: {reel_error_msg}")
                            if batch.id not in reel_status_tracker:
                                reel_status_tracker[batch.id] = {}
                            reel_status_tracker[batch.id][page['page_id']] = {
                                'status': 'failed',
                                'message': '❌ Reel Error',
                                'error': reel_error_msg[:50] + '...' if len(reel_error_msg) > 50 else reel_error_msg,
                                'page_name': page['page_name']
                            }
                    elif is_video and not post_as_reel:
                        print(f"⏭️ Skipping Reel posting for {page['page_name']} (checkbox not checked)")
                        if batch.id not in reel_status_tracker:
                            reel_status_tracker[batch.id] = {}
                        reel_status_tracker[batch.id][page['page_id']] = {
                            'status': 'skipped',
                            'message': '⏭️ Reel Skipped',
                            'page_name': page['page_name']
                        }
                    # Add comment if comment text is provided
                    result['comment_id'] = None
                    result['comment_status'] = 'none'
                    result['comment_error'] = None
                    result['comment_text'] = None
                    if comment_text and result['status'] == 'posted' and post_id:
                        try:
                            def replace_comment_address_placeholder(match):
                                placeholder = match.group(1).strip().lower()
                                if placeholder == 'address':
                                    return final_address or ''
                                return match.group(1).strip()
                            final_comment = re.sub(r'\{([^{}]+)\}', replace_comment_address_placeholder, comment_text)
                            result['comment_text'] = final_comment
                            print(f"💬 Adding comment to {page['page_name']}: {final_comment[:100]}...")
                            comment_id = add_comment_to_post(post_id, final_comment, access_token)
                            if comment_id:
                                result['comment_id'] = comment_id
                                result['comment_status'] = 'posted'
                                print(f"✅ Comment added successfully!")
                            else:
                                result['comment_status'] = 'failed'
                                result['comment_error'] = "Failed to add comment"
                        except Exception as comment_err:
                            result['comment_status'] = 'failed'
                            result['comment_error'] = str(comment_err)
                            print(f"❌ Comment failed for {page['page_name']}: {result['comment_error']}")
            except Exception as e:
                error_msg = str(e)
                
                # Create user-friendly error message for common issues
                user_friendly_error = error_msg
                if "413" in error_msg or "Payload Too Large" in error_msg:
                    user_friendly_error = "❌ File too large for Facebook upload. Please use a smaller file (under 500MB for videos, under 8MB for images)."
                elif "file too large" in error_msg.lower():
                    user_friendly_error = f"❌ {error_msg} Please compress your file and try again."
                elif "network connectivity" in error_msg.lower():
                    user_friendly_error = "❌ Network connection issue. Please check your internet connection and try again."
                elif "invalid token" in error_msg.lower():
                    user_friendly_error = "❌ Facebook access token expired or invalid. Please reconnect your Facebook account."
                elif "missing permission" in error_msg.lower():
                    user_friendly_error = "❌ Missing Facebook permissions. Please reconnect your account with proper permissions."
                elif "unsupported file format" in error_msg.lower():
                    user_friendly_error = f"❌ {error_msg}"
                elif "facebook returned empty response" in error_msg.lower():
                    if "413" in error_msg:
                        user_friendly_error = "❌ File too large for Facebook. Please use a smaller file and try again."
                    else:
                        user_friendly_error = "❌ Facebook server error. Please try again in a few minutes."
                
                result['error'] = user_friendly_error
                print(f"❌ POSTING ERROR: {error_msg}")

            # Save result to database - Skip for large files
            try:
                # Check file size to determine if we should skip database storage
                file_size = os.path.getsize(temp_filepath)
                skip_db_storage = file_size > 500 * 1024 * 1024  # 500MB
                
                if skip_db_storage:
                    print(f"⚠️ Skipping database storage for large file ({file_size / (1024 * 1024):.1f}MB > 500MB)")
                else:
                    # Determine media type based on file extension
                    file_extension = media_file.filename.lower()
                    if file_extension.endswith(('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp')):
                        media_type = 'image'
                    elif file_extension.endswith(('.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv', '.3gp', '.webm')):
                        media_type = 'video'
                    else:
                        media_type = 'unknown'

                    post_record = ScheduledPost(
                        batch_id=batch.id,
                        page_id=page['page_id'],
                        text=result['message'],
                        media_type=media_type,
                        media_filename=media_file.filename,
                        status=result['status'],
                        error_message=result['error'],
                        comment_text=result.get('comment_text'),
                        comment_id=result.get('comment_id'),
                        comment_status=result.get('comment_status', 'none'),
                        comment_error=result.get('comment_error'),
                        created_at=datetime.utcnow()
                    )
                    db.session.add(post_record)
                    db.session.commit()
                    print(f"💾 Saved result to database")
            except Exception as e:
                print(f"❌ Database error: {e}")

            posting_results.append(result)
            print(f"{'='*80}")
            
        # Clean up temp file
        try:
            if os.path.exists(temp_filepath):
                os.remove(temp_filepath)
                print(f"🗑️ Cleaned up temp file")
        except:
            pass
        
        print(f"✅ DIRECT POSTING COMPLETED!")
        # Redirect to results page immediately to show real-time updates
        return redirect(url_for('main.result', batch_id=batch.id))
    
    # GET: render form
    return render_template('schedule_post.html', pages=pages)
    
@bp.route('/save_permanent_address', methods=['POST'])
def save_permanent_address():
    """Save permanent address for a page via AJAX"""
    try:
        data = request.get_json()
        page_id = data.get('page_id')
        page_name = data.get('page_name')
        address = data.get('address')
        
        if not page_id or not address:
            return jsonify({'success': False, 'error': 'Missing required data'})
        
        # Save to database
        page_addr = PageAddress.query.filter_by(page_id=page_id).first()
        if page_addr:
            page_addr.address = address
            page_addr.page_name = page_name
            page_addr.updated_at = datetime.utcnow()
            print(f"✅ Updated permanent address for {page_name} ({page_id})")
        else:
            page_addr = PageAddress(page_id=page_id, page_name=page_name, address=address)
            db.session.add(page_addr)
            print(f"✅ Created new permanent address for {page_name} ({page_id})")
        
        db.session.commit()
        print(f"💾 Successfully saved permanent address to database for {page_name}")
        
        return jsonify({'success': True, 'message': 'Address saved successfully'})
        
    except Exception as e:
        print(f"❌ Error saving permanent address: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)})

@bp.route('/save-address', methods=['POST'])
def save_address():
    """Auto-save address functionality with enhanced feedback"""
    try:
        data = request.get_json()
        page_id = data.get('page_id')
        page_name = data.get('page_name')
        address = data.get('address', '').strip()
        
        if not page_id:
            return jsonify({'status': 'error', 'message': 'Page ID is required'})
        
        if not address:
            # Handle empty address - remove from database
            page_addr = PageAddress.query.filter_by(page_id=page_id).first()
            if page_addr:
                db.session.delete(page_addr)
                db.session.commit()
                print(f"🗑️ Removed empty address for {page_name} ({page_id})")
            return jsonify({'status': 'success', 'message': 'Address cleared'})
        
        # Save or update address
        page_addr = PageAddress.query.filter_by(page_id=page_id).first()
        if page_addr:
            page_addr.address = address
            page_addr.page_name = page_name or page_addr.page_name
            page_addr.updated_at = datetime.utcnow()
            print(f"🔄 Updated permanent address for {page_name} ({page_id}): {address[:50]}...")
        else:
            page_addr = PageAddress(
                page_id=page_id,
                page_name=page_name or f'Page {page_id}',
                address=address,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.session.add(page_addr)
            print(f"📝 Created new permanent address for {page_name} ({page_id}): {address[:50]}...")
        
        db.session.commit()
        print(f"💾 Auto-save successful for {page_name}")
        
        return jsonify({
            'status': 'success',
            'message': 'Address saved permanently',
            'address': address,
            'timestamp': datetime.utcnow().isoformat()
        })
        
    except Exception as e:
        print(f"❌ Auto-save error: {e}")
        db.session.rollback()
        return jsonify({
            'status': 'error',
            'message': f'Save failed: {str(e)}'
        })

@bp.route('/test-ajax')
def test_ajax():
    """Test endpoint to verify AJAX functionality"""
    return jsonify({
        'success': True,
        'message': 'Test message',
        'page_name': 'Test Page',
        'status': 'posted',
        'error': None
    })

@bp.route('/api/batch-status/<int:batch_id>')
def batch_status(batch_id):
    """Get real-time status of a batch"""
    try:
        batch = ScheduledPostBatch.query.get_or_404(batch_id)
        posts = ScheduledPost.query.filter_by(batch_id=batch.id).all()
        
        # Get page names
        page_tokens = get_page_tokens()
        page_info = {}
        if page_tokens:
            for page_id, token_info in page_tokens.items():
                page_name = token_info.get('name', f'Page {page_id}')
                page_info[page_id] = page_name
        
        # Prepare response data
        posts_data = []
        for post in posts:
            # Get page name
            if post.page_id in page_info:
                page_name = page_info[post.page_id]
            else:
                page_addr = PageAddress.query.filter_by(page_id=post.page_id).first()
                page_name = page_addr.page_name if page_addr else f'Page {post.page_id}'
            
            posts_data.append({
                'id': post.id,
                'page_id': post.page_id,
                'page_name': page_name,
                'status': post.status,
                'message': post.text,
                'error': post.error_message,
                'created_at': post.created_at.isoformat() if post.created_at else None
            })
        
        # Calculate statistics
        total_posts = len(posts)
        successful_posts = len([p for p in posts if p.status == 'posted'])
        failed_posts = len([p for p in posts if p.status == 'failed'])
        success_rate = (successful_posts / total_posts * 100) if total_posts > 0 else 0
        
        return jsonify({
            'batch_id': batch.id,
            'total_posts': total_posts,
            'successful_posts': successful_posts,
            'failed_posts': failed_posts,
            'success_rate': round(success_rate, 1),
            'posts': posts_data,
            'is_complete': total_posts == batch.total_selected_pages
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/result')
def result_redirect():
    """Show the most recent batch or redirect to main page if no batches exist"""
    # Get the most recent batch
    latest_batch = ScheduledPostBatch.query.order_by(ScheduledPostBatch.created_at.desc()).first()
    
    if latest_batch:
        # Redirect to the specific batch result page
        return redirect(url_for('main.result', batch_id=latest_batch.id))
    else:
        # No batches exist, redirect to main page
        return redirect(url_for('main.post_to_pages_route'))

@bp.route('/result/<int:batch_id>')
def result(batch_id):
    batch = ScheduledPostBatch.query.get_or_404(batch_id)
    posts = ScheduledPost.query.filter_by(batch_id=batch.id).all()
    print(f"[RESULT ROUTE] Found {len(posts)} posts for batch {batch.id}")
    
    # Get page information for displaying names
    page_tokens = get_page_tokens()
    page_info = {}
    
    # First, try to get page names from the token info (which already contains names)
    if page_tokens:
        for page_id, token_info in page_tokens.items():
            page_name = token_info.get('name', f'Page {page_id}')
            page_info[page_id] = page_name
            print(f"📄 Found page name for {page_id}: {page_name}")
    
    # Get page names from database for better display
    for post in posts:
        # First try to get from page_info (from tokens)
        if post.page_id in page_info:
            post.page_name = page_info[post.page_id]
            print(f"✅ Using page name from tokens: {post.page_name}")
        else:
            # Try to get from PageAddress table
            page_addr = PageAddress.query.filter_by(page_id=post.page_id).first()
            if page_addr and page_addr.page_name:
                post.page_name = page_addr.page_name
                print(f"✅ Using page name from database: {post.page_name}")
            else:
                # Try to get from Facebook API as fallback
                try:
                    if post.page_id in page_tokens:
                        token = page_tokens[post.page_id]['token']
                        url = f"https://graph.facebook.com/v18.0/{post.page_id}?fields=name&access_token={token}"
                        response = requests.get(url, timeout=5)
                        if response.status_code == 200:
                            data = response.json()
                            post.page_name = data.get('name', f'Page {post.page_id}')
                            print(f"✅ Using page name from Facebook API: {post.page_name}")
                        else:
                            post.page_name = f'Page {post.page_id}'
                            print(f"❌ Facebook API failed for {post.page_id}: {response.status_code}")
                    else:
                        post.page_name = f'Page {post.page_id}'
                        print(f"❌ No token found for {post.page_id}")
                except Exception as e:
                    post.page_name = f'Page {post.page_id}'
                    print(f"❌ Error fetching page name for {post.page_id}: {e}")
    
    token_warnings = check_facebook_token_expiry(page_tokens, alert_days=10, alert_minutes=10, collect_warnings=True)
    return render_template('result.html', batch=batch, posts=posts, token_warnings=token_warnings, PAGE_ACCESS_TOKENS=page_tokens, page_info=page_info)

@bp.route('/view_posts')
def view_posts():
    """View all posts across all batches"""
    try:
        # Get all posts ordered by creation date (newest first)
        posts = ScheduledPost.query.order_by(ScheduledPost.created_at.desc()).limit(100).all()
        
        # Get page tokens for additional context
        page_tokens = get_page_tokens()
        token_warnings = check_facebook_token_expiry(page_tokens, alert_days=10, alert_minutes=10, collect_warnings=True)
        
        # Get page names for display
        page_info = {}
        if page_tokens:
            for page_id, token_info in page_tokens.items():
                page_name = token_info.get('name', f'Page {page_id}')
                page_info[page_id] = page_name
        
        # Add page names to posts
        for post in posts:
            # First try to get from page_info (from tokens)
            if post.page_id in page_info:
                post.page_name = page_info[post.page_id]
            else:
                # Try to get from PageAddress table
                page_addr = PageAddress.query.filter_by(page_id=post.page_id).first()
                if page_addr and page_addr.page_name:
                    post.page_name = page_addr.page_name
                else:
                    # Try to get from Facebook API as fallback
                    try:
                        if post.page_id in page_tokens:
                            token = page_tokens[post.page_id]['token']
                            url = f"https://graph.facebook.com/v18.0/{post.page_id}?fields=name&access_token={token}"
                            response = requests.get(url, timeout=5)
                            if response.status_code == 200:
                                data = response.json()
                                post.page_name = data.get('name', f'Page {post.page_id}')
                            else:
                                post.page_name = f'Page {post.page_id}'
                        else:
                            post.page_name = f'Page {post.page_id}'
                    except Exception as e:
                        post.page_name = f'Page {post.page_id}'
        
        # Calculate summary statistics
        total_posts = len(posts)
        successful_posts = len([p for p in posts if p.status == 'posted'])
        failed_posts = len([p for p in posts if p.status == 'failed'])
        
        summary = {
            'total': total_posts,
            'successful': successful_posts,
            'failed': failed_posts,
            'success_rate': round((successful_posts / total_posts * 100) if total_posts > 0 else 0, 1)
        }
        
        return render_template('result.html', 
                             posts=posts, 
                             summary=summary,
                             token_warnings=token_warnings, 
                             PAGE_ACCESS_TOKENS=page_tokens,
                             page_info=page_info,
                             is_view_all=True)
    except Exception as e:
        flash(f'Error loading posts: {str(e)}', 'error')
        return redirect(url_for('main.post_to_pages_route'))

@bp.route('/post_reel', methods=['POST'])
def post_reel():
    """
    DEDICATED REEL ENDPOINT - Posts video as Facebook Reel using proper Reels API
    This is a separate endpoint specifically for Reel posting
    """
    try:
        print("🎬 REEL ENDPOINT: Starting Reel post processing...")
        # Get form data
        message = request.form.get('message', '')
        comment_text = request.form.get('comment_text', '')
        selected_pages = request.form.getlist('selected_pages[]')

        # Create batch for tracking results
        batch = ScheduledPostBatch()
        db.session.add(batch)
        db.session.flush()  # get batch.id
        batch.total_selected_pages = len(selected_pages)
        db.session.commit()

        # Get uploaded video file
        video_file = request.files.get('media')

        print(f"📝 Reel message: {message}")
        print(f"💬 Comment text: {comment_text}")
        print(f"📄 Selected pages: {selected_pages}")
        print(f"🎥 Video file: {video_file.filename if video_file else 'None'}")

        if not video_file:
            # Set batch-level status for frontend
            reel_status_tracker[batch.id] = {'error': 'Video file is required for Reel posting'}
            return jsonify({
                'success': False,
                'message': 'Video file is required for Reel posting'
            }), 400

        if not selected_pages:
            # Set batch-level status for frontend
            reel_status_tracker[batch.id] = {'error': 'No pages selected'}
            return jsonify({
                'success': False,
                'message': 'At least one page must be selected'
            }), 400

        # Validate video file
        allowed_extensions = {'.mp4', '.mov', '.avi', '.mkv', '.webm'}
        file_ext = os.path.splitext(video_file.filename.lower())[1]

        if file_ext not in allowed_extensions:
            return jsonify({
                'success': False,
                'message': f'Invalid video format. Allowed: {", ".join(allowed_extensions)}'
            }), 400

        # Save uploaded video
        filename = secure_filename(video_file.filename)
        timestamp = int(time.time())
        unique_filename = f"reel_{timestamp}_{filename}"
        upload_path = os.path.join(current_app.config['UPLOAD_FOLDER'], unique_filename)

        print(f"💾 Saving video to: {upload_path}")
        video_file.save(upload_path)

        # Get page tokens
        page_tokens = get_page_tokens()
        if not page_tokens:
            return jsonify({
                'success': False,
                'message': 'No page tokens found. Please check your configuration.'
            }), 500

        # Process each selected page
        results = []
        successful_posts = 0
        # Use batch.id for status tracking
        if batch.id not in reel_status_tracker:
            reel_status_tracker[batch.id] = {}
        for page_id in selected_pages:
            try:
                print(f"\n🎬 Processing Reel for page {page_id}...")

                if page_id not in page_tokens:
                    print(f"❌ Page token not found for {page_id}")
                    # Always set status for every page
                    reel_status_tracker[batch.id][page_id] = "❌ Page token not found"
                    results.append({
                        'page_id': page_id,
                        'page_name': page_tokens.get(page_id, {}).get('name', 'Unknown'),
                        'status': 'failed',
                        'error': 'Page token not found'
                    })
                    continue
                
                page_token = page_tokens[page_id]['token']
                page_name = page_tokens[page_id]['name']
                
                print(f"📄 Posting Reel to: {page_name}")
                
                # Upload video as Reel using the dedicated upload_reel function
                print(f"🚀 Starting Reel upload using Facebook Reels API...")
                reel_id = upload_reel(page_id, upload_path, page_token, message=message)
                
                if reel_id:
                    print(f"✅ Reel posted successfully! ID: {reel_id}")
                    print(f"📱 Please check your Facebook page's Reels section")
                    reel_status_tracker[batch.id][page_id] = f"✅ Reel posted successfully! ID: {reel_id}"
                    successful_posts += 1
                    
                    result = {
                        'page_id': page_id,
                        'page_name': page_name,
                        'status': 'posted',
                        'reel_id': reel_id,
                        'message': message
                    }
                    
                    # Add comment if provided
                    if comment_text and comment_text.strip():
                        print(f"💬 Adding comment to Reel...")
                        comment_id = add_comment_to_post(reel_id, comment_text, page_token)
                        
                        if comment_id:
                            print(f"✅ Comment added successfully! ID: {comment_id}")
                            result['comment_status'] = 'posted'
                            result['comment_id'] = comment_id
                            result['comment_text'] = comment_text
                        else:
                            print(f"❌ Failed to add comment")
                            result['comment_status'] = 'failed'
                            result['comment_text'] = comment_text
                            result['comment_error'] = 'Failed to add comment'
                    
                    results.append(result)
                    
                else:
                    print(f"❌ Reel upload failed for {page_name}")
                    print(f"💡 Reel failed - video was posted as regular video only")
                    reel_status_tracker[batch.id][page_id] = "❌ Reel upload failed"
                    results.append({
                        'page_id': page_id,
                        'page_name': page_name,
                        'status': 'failed',
                        'error': 'Reel upload failed',
                        'message': message
                    })
                    
            except Exception as e:
                error_msg = str(e)
                print(f"❌ Error posting Reel to {page_id}: {error_msg}")
                results.append({
                    'page_id': page_id,
                    'page_name': page_tokens.get(page_id, {}).get('name', 'Unknown'),
                    'status': 'failed',
                    'error': error_msg,
                    'message': message
                })
        
        # Clean up uploaded file
        try:
            if os.path.exists(upload_path):
                os.remove(upload_path)
                print(f"🗑️ Cleaned up uploaded file: {upload_path}")
        except Exception as e:
            print(f"⚠️ Could not clean up file: {e}")
        
        # Return results
        total_pages = len(selected_pages)
        success_rate = (successful_posts / total_pages * 100) if total_pages > 0 else 0
        
        print(f"📊 Reel posting completed: {successful_posts}/{total_pages} successful ({success_rate:.1f}%)")
        
        return jsonify({
            'success': successful_posts > 0,
            'message': f'Reel posting completed: {successful_posts}/{total_pages} successful',
            'results': results,
            'stats': {
                'total': total_pages,
                'successful': successful_posts,
                'failed': total_pages - successful_posts,
                'success_rate': success_rate
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        })


# Story status endpoint for real-time updates
@bp.route('/story_status/<int:batch_id>')
def get_story_status(batch_id):
    """Get real-time Story status for a batch"""
    try:
        batch_statuses = story_status_tracker.get(batch_id, {})
        return jsonify({
            'success': True,
            'story_statuses': batch_statuses
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        })


