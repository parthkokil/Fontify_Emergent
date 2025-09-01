from fastapi import FastAPI, APIRouter, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Dict, Optional
import uuid
from datetime import datetime, timezone
import asyncio
import io
import cv2
import numpy as np
import pytesseract
from PIL import Image
import base64
import json
import zipfile
import hashlib
import magic
import psutil
import time
from collections import defaultdict, deque
import tempfile

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI(
    title="Handwriting to Font Generator API",
    description="Convert handwriting samples into custom fonts with OCR and character extraction",
    version="1.0.0"
)

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Configuration
UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("character_output")
FONT_DIR = Path("generated_fonts")
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
FONT_DIR.mkdir(exist_ok=True)

# Tesseract configuration - adjust path based on your system
# For Windows: 
# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# For Linux/macOS (usually auto-detected):
try:
    # Test if tesseract is available
    pytesseract.image_to_string(np.ones((50, 200), dtype=np.uint8) * 255)
except:
    # If not found, try common paths
    possible_paths = [
        '/usr/bin/tesseract',
        '/usr/local/bin/tesseract',
        '/opt/homebrew/bin/tesseract',
        r'C:\Program Files\Tesseract-OCR\tesseract.exe'
    ]
    
    for path in possible_paths:
        if os.path.exists(path):
            pytesseract.pytesseract.tesseract_cmd = path
            break


# Models
class ProcessingTask(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    filename: str
    status: str = "processing"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    character_count: int = 0
    reliable_characters: int = 0
    error_message: Optional[str] = None

class CharacterData(BaseModel):
    id: str
    text: str
    confidence: float
    is_reliable: bool
    bounding_box: Dict
    image_base64: str
    position: int

class FontGenerationRequest(BaseModel):
    task_id: str
    characters: List[Dict]
    font_name: Optional[str] = "Custom Handwriting"

class PDFExportRequest(BaseModel):
    text: str
    font_data: Dict
    font_size: int = 24


# Image Processing Classes
class ImageProcessor:
    def __init__(self):
        self.kernel_sizes = {
            'noise_removal': (5, 5),
            'morphology': (3, 3),
            'dilation': (2, 2)
        }
    
    async def preprocess_image(self, image_bytes: bytes) -> np.ndarray:
        """Comprehensive image preprocessing for handwriting OCR"""
        try:
            # Convert bytes to numpy array
            nparr = np.frombuffer(image_bytes, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if image is None:
                raise ValueError("Could not decode image")
            
            # Optimize image size for processing
            image = self.optimize_image_size(image)
            
            # Convert to grayscale
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            
            # Noise removal using median blur
            denoised = cv2.medianBlur(gray, 5)
            
            # Apply Gaussian blur for smoothing
            blurred = cv2.GaussianBlur(denoised, (5, 5), 0)
            
            # Binary thresholding with Otsu's method
            _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            
            # Morphological operations to improve character connectivity
            kernel = np.ones(self.kernel_sizes['morphology'], np.uint8)
            
            # Closing operation to fill gaps in characters
            closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=2)
            
            # Opening operation to separate connected characters
            opened = cv2.morphologyEx(closed, cv2.MORPH_OPEN, kernel, iterations=1)
            
            # Deskew correction
            deskewed = await self.correct_skew(opened)
            
            return deskewed
            
        except Exception as e:
            raise ValueError(f"Image preprocessing failed: {str(e)}")
    
    def optimize_image_size(self, image: np.ndarray, max_dimension: int = 2000) -> np.ndarray:
        """Resize image if too large to improve processing speed"""
        h, w = image.shape[:2]
        
        if max(h, w) > max_dimension:
            scale_factor = max_dimension / max(h, w)
            new_w = int(w * scale_factor)
            new_h = int(h * scale_factor)
            
            return cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        
        return image
    
    async def correct_skew(self, image: np.ndarray) -> np.ndarray:
        """Correct text skew using minimum area rectangle"""
        coords = np.column_stack(np.where(image > 0))
        if len(coords) < 5:
            return image
            
        angle = cv2.minAreaRect(coords)[-1]
        
        # Normalize angle
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle
        
        # Rotate image to correct skew
        if abs(angle) > 1:  # Only correct significant skews
            (h, w) = image.shape[:2]
            center = (w // 2, h // 2)
            M = cv2.getRotationMatrix2D(center, angle, 1.0)
            rotated = cv2.warpAffine(image, M, (w, h), 
                                   flags=cv2.INTER_CUBIC, 
                                   borderMode=cv2.BORDER_REPLICATE)
            return rotated
        
        return image


class CharacterSegmenter:
    def __init__(self):
        self.min_char_width = 10
        self.min_char_height = 15
        self.min_char_area = 200
        self.max_aspect_ratio = 8.0
        self.character_spacing_threshold = 5
    
    async def segment_characters(self, processed_image: np.ndarray) -> List[Dict]:
        """Extract individual characters from preprocessed image"""
        # Find contours in the processed image
        contours, hierarchy = cv2.findContours(
            processed_image, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        
        characters = []
        
        # Sort contours from left to right for proper character order
        contours = sorted(contours, key=lambda c: cv2.boundingRect(c)[0])
        
        for i, contour in enumerate(contours):
            # Get bounding rectangle for contour
            x, y, w, h = cv2.boundingRect(contour)
            
            # Filter out noise based on size constraints
            if not self._is_valid_character(w, h, cv2.contourArea(contour)):
                continue
            
            # Extract character region
            char_roi = processed_image[y:y+h, x:x+w]
            
            # Apply additional processing to character
            cleaned_char = await self._clean_character(char_roi)
            
            # Pad character to standard size
            padded_char = await self._pad_character(cleaned_char, target_size=(64, 64))
            
            character_data = {
                'id': str(uuid.uuid4()),
                'image': padded_char,
                'bounding_box': {'x': x, 'y': y, 'width': w, 'height': h},
                'area': cv2.contourArea(contour),
                'aspect_ratio': w / h,
                'position': i
            }
            
            characters.append(character_data)
        
        return characters
    
    def _is_valid_character(self, width: int, height: int, area: float) -> bool:
        """Validate character dimensions and area"""
        if width < self.min_char_width or height < self.min_char_height:
            return False
        
        if area < self.min_char_area:
            return False
        
        aspect_ratio = width / height
        if aspect_ratio > self.max_aspect_ratio:
            return False
        
        return True
    
    async def _clean_character(self, char_image: np.ndarray) -> np.ndarray:
        """Apply character-specific cleaning operations"""
        # Remove small noise artifacts
        kernel = np.ones((2, 2), np.uint8)
        cleaned = cv2.morphologyEx(char_image, cv2.MORPH_OPEN, kernel)
        
        # Fill small holes in character
        filled = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel)
        
        return filled
    
    async def _pad_character(self, char_image: np.ndarray, target_size: tuple) -> np.ndarray:
        """Pad character to standard size maintaining aspect ratio"""
        h, w = char_image.shape
        target_h, target_w = target_size
        
        # Calculate scaling factor to fit within target size
        scale = min(target_w / w, target_h / h)
        
        # Resize character maintaining aspect ratio
        new_w = int(w * scale)
        new_h = int(h * scale)
        
        resized = cv2.resize(char_image, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
        
        # Create padded image with white background
        padded = np.ones(target_size, dtype=np.uint8) * 255
        
        # Center the character in the padded image
        start_y = (target_h - new_h) // 2
        start_x = (target_w - new_w) // 2
        
        padded[start_y:start_y+new_h, start_x:start_x+new_w] = resized
        
        return padded


class OCREngine:
    def __init__(self):
        self.config_options = {
            'standard': r'--oem 3 --psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789',
            'handwriting': r'--oem 3 --psm 8 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789',
            'single_char': r'--oem 3 --psm 10 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
        }
        self.confidence_threshold = 70
    
    async def recognize_character(self, char_image: np.ndarray) -> Dict:
        """Recognize single character with confidence scoring"""
        try:
            # Use single character PSM mode
            config = self.config_options['single_char']
            
            # Perform OCR
            text = pytesseract.image_to_string(char_image, config=config).strip()
            
            # Get confidence data
            confidence_data = pytesseract.image_to_data(
                char_image,
                output_type=pytesseract.Output.DICT,
                config=config
            )
            
            # Calculate average confidence
            confidences = [int(conf) for conf in confidence_data['conf'] if int(conf) > 0]
            avg_confidence = np.mean(confidences) if confidences else 0
            
            return {
                'text': text,
                'confidence': avg_confidence,
                'is_reliable': avg_confidence >= self.confidence_threshold,
                'raw_confidences': confidences
            }
            
        except Exception as e:
            return {
                'text': '',
                'confidence': 0,
                'is_reliable': False,
                'error': str(e)
            }


class HandwritingProcessor:
    def __init__(self):
        self.processor = ImageProcessor()
        self.segmenter = CharacterSegmenter()
        self.ocr_engine = OCREngine()
        self.active_tasks = {}
    
    async def process_handwriting_image(self, image_bytes: bytes, task_id: str, confidence_threshold: int = 70) -> Dict:
        """Complete handwriting processing pipeline"""
        try:
            # Update confidence threshold
            self.ocr_engine.confidence_threshold = confidence_threshold
            
            # Preprocess image
            processed_image = await self.processor.preprocess_image(image_bytes)
            
            # Segment characters
            characters = await self.segmenter.segment_characters(processed_image)
            
            # Process each character with OCR
            character_results = []
            for char_data in characters:
                ocr_result = await self.ocr_engine.recognize_character(char_data['image'])
                
                # Combine character data with OCR results
                char_result = {
                    **char_data,
                    'ocr': ocr_result,
                    'image_base64': self._image_to_base64(char_data['image'])
                }
                character_results.append(char_result)
            
            results = {
                'task_id': task_id,
                'characters': character_results,
                'character_count': len(character_results),
                'reliable_characters': len([c for c in character_results if c['ocr']['is_reliable']]),
                'processing_status': 'completed'
            }
            
            # Save results
            await self._save_results(task_id, results)
            
            return results
            
        except Exception as e:
            error_result = {
                'task_id': task_id,
                'processing_status': 'failed',
                'error': str(e)
            }
            await self._save_results(task_id, error_result)
            return error_result
    
    def _image_to_base64(self, image: np.ndarray) -> str:
        """Convert numpy image to base64 string"""
        _, buffer = cv2.imencode('.png', image)
        image_base64 = base64.b64encode(buffer).decode('utf-8')
        return image_base64
    
    async def _save_results(self, task_id: str, results: Dict):
        """Save processing results to storage"""
        results_path = OUTPUT_DIR / f"{task_id}.json"
        with open(results_path, 'w') as f:
            json.dump(results, f, indent=2, default=str)


class SecurityManager:
    def __init__(self):
        self.max_file_size = 10 * 1024 * 1024  # 10MB
        self.allowed_mime_types = {
            'image/jpeg', 'image/png', 'image/tiff', 'image/bmp', 'application/pdf'
        }
        self.max_requests_per_minute = 30
        self.request_history = {}
    
    async def validate_upload_file(self, file: UploadFile) -> bool:
        """Comprehensive file validation"""
        # Check file size
        if file.size and file.size > self.max_file_size:
            raise HTTPException(
                status_code=413,
                detail=f"File too large. Maximum size: {self.max_file_size // 1024 // 1024}MB"
            )
        
        # Verify MIME type
        if file.content_type not in self.allowed_mime_types:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file type. Allowed types: {', '.join(self.allowed_mime_types)}"
            )
        
        return True


# Initialize components
handwriting_processor = HandwritingProcessor()
security_manager = SecurityManager()


# API Endpoints
@api_router.get("/")
async def root():
    return {"message": "Handwriting to Font Generator API", "version": "1.0.0"}


@api_router.post("/process-handwriting")
async def process_handwriting(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    confidence_threshold: int = 70
):
    """Process handwriting image and extract characters"""
    # Validate file
    await security_manager.validate_upload_file(file)
    
    # Generate task ID
    task_id = str(uuid.uuid4())
    
    try:
        # Read file content
        file_content = await file.read()
        
        # Add background task for processing
        background_tasks.add_task(
            handwriting_processor.process_handwriting_image,
            file_content,
            task_id,
            confidence_threshold
        )
        
        return {
            "task_id": task_id,
            "status": "processing",
            "message": "Handwriting processing started",
            "filename": file.filename
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")


@api_router.get("/results/{task_id}")
async def get_processing_results(task_id: str):
    """Retrieve processing results for a task"""
    results_path = OUTPUT_DIR / f"{task_id}.json"
    
    if not results_path.exists():
        raise HTTPException(status_code=404, detail="Task results not found")
    
    try:
        with open(results_path, 'r') as f:
            results = json.load(f)
        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading results: {str(e)}")


@api_router.post("/generate-font")
async def generate_font(request: FontGenerationRequest):
    """Generate font from extracted characters (placeholder implementation)"""
    try:
        # This is a placeholder implementation
        # In a real application, you would use libraries like fontforge or fonttools
        # to create actual font files from the character images
        
        reliable_chars = [char for char in request.characters if char.get('ocr', {}).get('is_reliable', False)]
        
        if len(reliable_chars) < 10:
            raise HTTPException(
                status_code=400, 
                detail="Need at least 10 reliable characters to generate a font"
            )
        
        # Simulate font generation
        font_data = {
            'font_name': request.font_name,
            'font_family': f"CustomHandwriting_{request.task_id[:8]}",
            'character_count': len(reliable_chars),
            'status': 'generated',
            'download_url': f"/api/download-font/{request.task_id}",
            'created_at': datetime.now(timezone.utc).isoformat()
        }
        
        # Save font data
        font_path = FONT_DIR / f"{request.task_id}.json"
        with open(font_path, 'w') as f:
            json.dump(font_data, f, indent=2)
        
        return font_data
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Font generation failed: {str(e)}")


@api_router.post("/export-pdf")
async def export_pdf(request: PDFExportRequest):
    """Export text as PDF using custom font (placeholder implementation)"""
    try:
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import letter
        
        # Create PDF in memory
        buffer = io.BytesIO()
        p = canvas.Canvas(buffer, pagesize=letter)
        
        # Add text (using default font for now - in real implementation would use custom font)
        p.setFont("Helvetica", request.font_size)
        
        # Split text into lines and add to PDF
        lines = request.text.split('\n')
        y = 750
        for line in lines:
            p.drawString(50, y, line)
            y -= request.font_size + 5
            if y < 50:  # Start new page if needed
                p.showPage()
                y = 750
        
        p.save()
        
        buffer.seek(0)
        
        return StreamingResponse(
            io.BytesIO(buffer.read()),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=handwriting-document.pdf"}
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF export failed: {str(e)}")


@api_router.get("/health")
async def health_check():
    """API health check endpoint"""
    try:
        # Test Tesseract availability
        test_image = np.ones((50, 200), dtype=np.uint8) * 255
        cv2.putText(test_image, "TEST", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, 0, 2)
        pytesseract.image_to_string(test_image)
        
        return {
            "status": "healthy",
            "tesseract": "available",
            "opencv": cv2.__version__,
            "timestamp": time.time()
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "timestamp": time.time()
        }


# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()