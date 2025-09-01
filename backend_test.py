import requests
import sys
import time
import json
import io
from PIL import Image, ImageDraw, ImageFont
import base64
from datetime import datetime

class FontifyAPITester:
    def __init__(self, base_url="https://fontify-hand.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.tests_run = 0
        self.tests_passed = 0
        self.task_id = None

    def log_test(self, name, success, details=""):
        """Log test results"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {name} - PASSED {details}")
        else:
            print(f"❌ {name} - FAILED {details}")
        return success

    def create_test_image(self):
        """Create a simple test handwriting image"""
        # Create a white image
        img = Image.new('RGB', (800, 200), color='white')
        draw = ImageDraw.Draw(img)
        
        # Draw some text that looks like handwriting
        try:
            # Try to use a basic font
            font = ImageFont.load_default()
        except:
            font = None
        
        # Draw sample text
        text = "ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789"
        draw.text((10, 50), text, fill='black', font=font)
        draw.text((10, 100), "The quick brown fox jumps over the lazy dog", fill='black', font=font)
        
        # Convert to bytes
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='PNG')
        img_byte_arr.seek(0)
        return img_byte_arr

    def test_health_endpoint(self):
        """Test the health check endpoint"""
        try:
            response = requests.get(f"{self.api_url}/health", timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                tesseract_available = data.get('tesseract') == 'available'
                opencv_version = data.get('opencv')
                
                details = f"- Tesseract: {data.get('tesseract', 'unknown')}, OpenCV: {opencv_version}"
                return self.log_test("Health Check", tesseract_available, details)
            else:
                return self.log_test("Health Check", False, f"Status: {response.status_code}")
                
        except Exception as e:
            return self.log_test("Health Check", False, f"Error: {str(e)}")

    def test_root_endpoint(self):
        """Test the root API endpoint"""
        try:
            response = requests.get(f"{self.api_url}/", timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                has_message = 'message' in data and 'version' in data
                return self.log_test("Root Endpoint", has_message, f"- {data.get('message', '')}")
            else:
                return self.log_test("Root Endpoint", False, f"Status: {response.status_code}")
                
        except Exception as e:
            return self.log_test("Root Endpoint", False, f"Error: {str(e)}")

    def test_file_upload_validation(self):
        """Test file upload validation"""
        try:
            # Test with oversized file (simulate)
            large_data = b'x' * (11 * 1024 * 1024)  # 11MB
            files = {'file': ('large.png', io.BytesIO(large_data), 'image/png')}
            
            response = requests.post(
                f"{self.api_url}/process-handwriting",
                files=files,
                data={'confidence_threshold': 70},
                timeout=10
            )
            
            # Should fail with 413 or 400
            size_validation_works = response.status_code in [413, 400]
            
            # Test with invalid file type
            files = {'file': ('test.txt', io.BytesIO(b'invalid content'), 'text/plain')}
            response = requests.post(
                f"{self.api_url}/process-handwriting",
                files=files,
                data={'confidence_threshold': 70},
                timeout=10
            )
            
            type_validation_works = response.status_code in [400, 422]
            
            success = size_validation_works and type_validation_works
            details = f"- Size validation: {'✓' if size_validation_works else '✗'}, Type validation: {'✓' if type_validation_works else '✗'}"
            
            return self.log_test("File Upload Validation", success, details)
            
        except Exception as e:
            return self.log_test("File Upload Validation", False, f"Error: {str(e)}")

    def test_handwriting_processing(self):
        """Test the main handwriting processing workflow"""
        try:
            # Create test image
            test_image = self.create_test_image()
            
            # Upload for processing
            files = {'file': ('handwriting.png', test_image, 'image/png')}
            data = {'confidence_threshold': 70}
            
            response = requests.post(
                f"{self.api_url}/process-handwriting",
                files=files,
                data=data,
                timeout=30
            )
            
            if response.status_code != 200:
                return self.log_test("Handwriting Processing - Upload", False, f"Status: {response.status_code}")
            
            result = response.json()
            self.task_id = result.get('task_id')
            
            if not self.task_id:
                return self.log_test("Handwriting Processing - Upload", False, "No task_id returned")
            
            upload_success = self.log_test("Handwriting Processing - Upload", True, f"Task ID: {self.task_id[:8]}...")
            
            # Wait and poll for results
            max_attempts = 12  # 1 minute max
            for attempt in range(max_attempts):
                time.sleep(5)  # Wait 5 seconds between polls
                
                try:
                    response = requests.get(f"{self.api_url}/results/{self.task_id}", timeout=10)
                    
                    if response.status_code == 404:
                        continue  # Still processing
                    elif response.status_code == 200:
                        results = response.json()
                        status = results.get('processing_status')
                        
                        if status == 'completed':
                            char_count = results.get('character_count', 0)
                            reliable_count = results.get('reliable_characters', 0)
                            details = f"- Characters: {char_count}, Reliable: {reliable_count}"
                            return self.log_test("Handwriting Processing - Complete", True, details)
                        elif status == 'failed':
                            error = results.get('error', 'Unknown error')
                            return self.log_test("Handwriting Processing - Complete", False, f"Processing failed: {error}")
                    else:
                        return self.log_test("Handwriting Processing - Complete", False, f"Status: {response.status_code}")
                        
                except Exception as e:
                    continue
            
            return self.log_test("Handwriting Processing - Complete", False, "Timeout waiting for results")
            
        except Exception as e:
            return self.log_test("Handwriting Processing", False, f"Error: {str(e)}")

    def test_font_generation(self):
        """Test font generation endpoint"""
        if not self.task_id:
            return self.log_test("Font Generation", False, "No task_id available (previous test failed)")
        
        try:
            # Get processing results first
            response = requests.get(f"{self.api_url}/results/{self.task_id}", timeout=10)
            
            if response.status_code != 200:
                return self.log_test("Font Generation", False, "Could not get processing results")
            
            results = response.json()
            characters = results.get('characters', [])
            
            if not characters:
                return self.log_test("Font Generation", False, "No characters available")
            
            # Test font generation
            font_request = {
                'task_id': self.task_id,
                'characters': characters,
                'font_name': 'Test Font'
            }
            
            response = requests.post(
                f"{self.api_url}/generate-font",
                json=font_request,
                timeout=30
            )
            
            if response.status_code == 200:
                font_data = response.json()
                font_name = font_data.get('font_name')
                char_count = font_data.get('character_count', 0)
                details = f"- Font: {font_name}, Characters: {char_count}"
                return self.log_test("Font Generation", True, details)
            else:
                error_detail = ""
                try:
                    error_data = response.json()
                    error_detail = error_data.get('detail', '')
                except:
                    pass
                return self.log_test("Font Generation", False, f"Status: {response.status_code} {error_detail}")
                
        except Exception as e:
            return self.log_test("Font Generation", False, f"Error: {str(e)}")

    def test_pdf_export(self):
        """Test PDF export functionality"""
        try:
            # Test PDF export with dummy font data
            pdf_request = {
                'text': 'This is a test document for PDF export.',
                'font_data': {
                    'font_name': 'Test Font',
                    'font_family': 'TestFont'
                },
                'font_size': 24
            }
            
            response = requests.post(
                f"{self.api_url}/export-pdf",
                json=pdf_request,
                timeout=30
            )
            
            if response.status_code == 200:
                # Check if response is PDF
                content_type = response.headers.get('content-type', '')
                is_pdf = 'application/pdf' in content_type
                pdf_size = len(response.content)
                details = f"- Content-Type: {content_type}, Size: {pdf_size} bytes"
                return self.log_test("PDF Export", is_pdf and pdf_size > 0, details)
            else:
                return self.log_test("PDF Export", False, f"Status: {response.status_code}")
                
        except Exception as e:
            return self.log_test("PDF Export", False, f"Error: {str(e)}")

    def test_error_handling(self):
        """Test various error conditions"""
        try:
            # Test non-existent task ID
            response = requests.get(f"{self.api_url}/results/non-existent-task-id", timeout=10)
            not_found_works = response.status_code == 404
            
            # Test invalid endpoint
            response = requests.get(f"{self.api_url}/invalid-endpoint", timeout=10)
            invalid_endpoint_works = response.status_code == 404
            
            success = not_found_works and invalid_endpoint_works
            details = f"- 404 for missing task: {'✓' if not_found_works else '✗'}, 404 for invalid endpoint: {'✓' if invalid_endpoint_works else '✗'}"
            
            return self.log_test("Error Handling", success, details)
            
        except Exception as e:
            return self.log_test("Error Handling", False, f"Error: {str(e)}")

    def run_all_tests(self):
        """Run all backend tests"""
        print("🚀 Starting Fontify Backend API Tests")
        print(f"📍 Testing against: {self.base_url}")
        print("=" * 60)
        
        # Run tests in order
        self.test_root_endpoint()
        self.test_health_endpoint()
        self.test_file_upload_validation()
        self.test_handwriting_processing()
        self.test_font_generation()
        self.test_pdf_export()
        self.test_error_handling()
        
        # Print summary
        print("=" * 60)
        print(f"📊 Test Summary: {self.tests_passed}/{self.tests_run} tests passed")
        
        if self.tests_passed == self.tests_run:
            print("🎉 All backend tests passed!")
            return 0
        else:
            print(f"⚠️  {self.tests_run - self.tests_passed} tests failed")
            return 1

def main():
    tester = FontifyAPITester()
    return tester.run_all_tests()

if __name__ == "__main__":
    sys.exit(main())