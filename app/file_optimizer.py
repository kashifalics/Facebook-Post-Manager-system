"""
File Optimizer Module for Facebook Post Scheduler
Handles automatic compression and optimization of images and videos
to meet Facebook's file size requirements.
"""

import os
import tempfile
from PIL import Image, ImageOps
import subprocess
import shutil
from typing import Tuple, Optional

class FileOptimizer:
    """Handles file compression and optimization for Facebook uploads."""
    
    # Facebook file size limits
    FACEBOOK_LIMITS = {
        'story_image': 8 * 1024 * 1024,      # 8MB
        'story_video': 4 * 1024 * 1024 * 1024, # 4GB
        'post_image': 8 * 1024 * 1024,       # 8MB  
        'post_video': 4 * 1024 * 1024 * 1024, # 4GB
        'reel_video': 4 * 1024 * 1024 * 1024  # 4GB
    }
    
    # Recommended sizes for better performance
    RECOMMENDED_LIMITS = {
        'story_image': 4 * 1024 * 1024,      # 4MB
        'story_video': 500 * 1024 * 1024,    # 500MB
        'post_image': 4 * 1024 * 1024,       # 4MB
        'post_video': 1 * 1024 * 1024 * 1024, # 1GB
        'reel_video': 500 * 1024 * 1024      # 500MB
    }
    
    @staticmethod
    def get_file_size(filepath: str) -> int:
        """Get file size in bytes."""
        return os.path.getsize(filepath)
    
    @staticmethod
    def get_file_size_mb(filepath: str) -> float:
        """Get file size in MB."""
        return FileOptimizer.get_file_size(filepath) / (1024 * 1024)
    
    @staticmethod
    def is_image(filepath: str) -> bool:
        """Check if file is an image."""
        ext = os.path.splitext(filepath)[1].lower()
        return ext in {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'}
    
    @staticmethod
    def is_video(filepath: str) -> bool:
        """Check if file is a video."""
        ext = os.path.splitext(filepath)[1].lower()
        return ext in {'.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv'}
    
    @staticmethod
    def compress_image(input_path: str, output_path: str, target_size_mb: float = 4.0, quality: int = 85) -> Tuple[bool, str]:
        """
        Compress an image to target size.
        
        Args:
            input_path: Path to input image
            output_path: Path for compressed output
            target_size_mb: Target size in MB
            quality: JPEG quality (1-100)
            
        Returns:
            Tuple of (success, message)
        """
        try:
            with Image.open(input_path) as img:
                # Convert to RGB if necessary (for JPEG)
                if img.mode in ('RGBA', 'P'):
                    img = img.convert('RGB')
                
                # Auto-orient based on EXIF data
                img = ImageOps.exif_transpose(img)
                
                original_size = FileOptimizer.get_file_size_mb(input_path)
                target_size_bytes = target_size_mb * 1024 * 1024
                
                # If already under target size, just copy
                if FileOptimizer.get_file_size(input_path) <= target_size_bytes:
                    shutil.copy2(input_path, output_path)
                    return True, f"Image already under target size ({original_size:.1f}MB)"
                
                # Try different quality levels
                for q in range(quality, 20, -10):
                    img.save(output_path, 'JPEG', quality=q, optimize=True)
                    
                    if FileOptimizer.get_file_size(output_path) <= target_size_bytes:
                        new_size = FileOptimizer.get_file_size_mb(output_path)
                        return True, f"Image compressed from {original_size:.1f}MB to {new_size:.1f}MB (quality: {q})"
                
                # If still too large, resize image
                width, height = img.size
                scale_factor = 0.8
                
                while FileOptimizer.get_file_size(output_path) > target_size_bytes and scale_factor > 0.3:
                    new_width = int(width * scale_factor)
                    new_height = int(height * scale_factor)
                    
                    resized_img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
                    resized_img.save(output_path, 'JPEG', quality=75, optimize=True)
                    
                    if FileOptimizer.get_file_size(output_path) <= target_size_bytes:
                        new_size = FileOptimizer.get_file_size_mb(output_path)
                        return True, f"Image resized and compressed from {original_size:.1f}MB to {new_size:.1f}MB"
                    
                    scale_factor -= 0.1
                
                # Final attempt with lowest quality
                img.save(output_path, 'JPEG', quality=30, optimize=True)
                new_size = FileOptimizer.get_file_size_mb(output_path)
                
                if FileOptimizer.get_file_size(output_path) <= target_size_bytes:
                    return True, f"Image heavily compressed from {original_size:.1f}MB to {new_size:.1f}MB"
                else:
                    return False, f"Could not compress image below {target_size_mb}MB (current: {new_size:.1f}MB)"
                    
        except Exception as e:
            return False, f"Image compression failed: {str(e)}"
    
    @staticmethod
    def compress_video_ffmpeg(input_path: str, output_path: str, target_size_mb: float = 500.0) -> Tuple[bool, str]:
        """
        Compress video using FFmpeg (if available).
        
        Args:
            input_path: Path to input video
            output_path: Path for compressed output
            target_size_mb: Target size in MB
            
        Returns:
            Tuple of (success, message)
        """
        try:
            # Check if FFmpeg is available
            result = subprocess.run(['ffmpeg', '-version'], 
                                  capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                return False, "FFmpeg not found. Please install FFmpeg for video compression."
            
            original_size = FileOptimizer.get_file_size_mb(input_path)
            target_size_bytes = target_size_mb * 1024 * 1024
            
            # If already under target size, just copy
            if FileOptimizer.get_file_size(input_path) <= target_size_bytes:
                shutil.copy2(input_path, output_path)
                return True, f"Video already under target size ({original_size:.1f}MB)"
            
            # Get video duration for bitrate calculation
            probe_cmd = [
                'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
                '-of', 'default=noprint_wrappers=1:nokey=1', input_path
            ]
            
            duration_result = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=30)
            if duration_result.returncode != 0:
                duration = 60  # Default fallback
            else:
                try:
                    duration = float(duration_result.stdout.strip())
                except:
                    duration = 60
            
            # Calculate target bitrate (leaving some margin)
            target_bitrate = int((target_size_bytes * 8) / duration * 0.9)  # 90% of calculated bitrate
            target_bitrate = max(target_bitrate, 500000)  # Minimum 500kbps
            
            # FFmpeg compression command
            cmd = [
                'ffmpeg', '-i', input_path,
                '-c:v', 'libx264',
                '-b:v', str(target_bitrate),
                '-c:a', 'aac',
                '-b:a', '128k',
                '-movflags', '+faststart',
                '-y', output_path
            ]
            
            print(f"🎬 Compressing video with target bitrate: {target_bitrate//1000}kbps")
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)  # 30 min timeout
            
            if result.returncode == 0 and os.path.exists(output_path):
                new_size = FileOptimizer.get_file_size_mb(output_path)
                if FileOptimizer.get_file_size(output_path) <= target_size_bytes:
                    return True, f"Video compressed from {original_size:.1f}MB to {new_size:.1f}MB"
                else:
                    return False, f"Video compression incomplete. Size: {new_size:.1f}MB (target: {target_size_mb}MB)"
            else:
                return False, f"FFmpeg compression failed: {result.stderr}"
                
        except subprocess.TimeoutExpired:
            return False, "Video compression timed out (30 minutes)"
        except Exception as e:
            return False, f"Video compression failed: {str(e)}"
    
    @staticmethod
    def optimize_for_facebook(input_path: str, upload_type: str = 'post') -> Tuple[str, str]:
        """
        Optimize file for Facebook upload.
        
        Args:
            input_path: Path to input file
            upload_type: Type of upload ('post', 'story', 'reel')
            
        Returns:
            Tuple of (optimized_file_path, message)
        """
        if not os.path.exists(input_path):
            raise FileNotFoundError(f"Input file not found: {input_path}")
        
        file_ext = os.path.splitext(input_path)[1].lower()
        original_size = FileOptimizer.get_file_size_mb(input_path)
        
        # Create temporary output file
        temp_dir = tempfile.gettempdir()
        temp_filename = f"optimized_{os.path.basename(input_path)}"
        output_path = os.path.join(temp_dir, temp_filename)
        
        # Determine limits based on upload type
        if FileOptimizer.is_image(input_path):
            limit_key = f"{upload_type}_image"
            recommended_mb = FileOptimizer.RECOMMENDED_LIMITS.get(limit_key, 4.0) / (1024 * 1024)
            max_mb = FileOptimizer.FACEBOOK_LIMITS.get(limit_key, 8 * 1024 * 1024) / (1024 * 1024)
            
            # Check if optimization is needed
            if original_size <= recommended_mb:
                return input_path, f"Image size ({original_size:.1f}MB) is already optimal"
            
            if original_size > max_mb:
                success, message = FileOptimizer.compress_image(input_path, output_path, recommended_mb)
                if success:
                    return output_path, f"✅ {message}"
                else:
                    return input_path, f"❌ {message}"
            else:
                return input_path, f"Image size ({original_size:.1f}MB) is acceptable but could be optimized"
                
        elif FileOptimizer.is_video(input_path):
            limit_key = f"{upload_type}_video"
            recommended_mb = FileOptimizer.RECOMMENDED_LIMITS.get(limit_key, 500 * 1024 * 1024) / (1024 * 1024)
            max_mb = FileOptimizer.FACEBOOK_LIMITS.get(limit_key, 4 * 1024 * 1024 * 1024) / (1024 * 1024)
            
            # Check if optimization is needed
            if original_size <= recommended_mb:
                return input_path, f"Video size ({original_size:.1f}MB) is already optimal"
            
            if original_size > max_mb:
                success, message = FileOptimizer.compress_video_ffmpeg(input_path, output_path, recommended_mb)
                if success:
                    return output_path, f"✅ {message}"
                else:
                    return input_path, f"❌ {message}"
            else:
                return input_path, f"Video size ({original_size:.1f}MB) is acceptable but large"
        
        else:
            return input_path, f"Unsupported file type: {file_ext}"