import React, { useState, useRef } from 'react';
import './App.css';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './components/ui/card';
import { Button } from './components/ui/button';
import { Input } from './components/ui/input';
import { Label } from './components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from './components/ui/tabs';
import { Progress } from './components/ui/progress';
import { Badge } from './components/ui/badge';
import { Textarea } from './components/ui/textarea';
import { Slider } from './components/ui/slider';
import { Separator } from './components/ui/separator';
import { Upload, FileText, Download, Type, Wand2, Eye, Settings, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import axios from 'axios';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;

function App() {
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [processingProgress, setProcessingProgress] = useState(0);
  const [taskId, setTaskId] = useState(null);
  const [extractedCharacters, setExtractedCharacters] = useState([]);
  const [generatedFont, setGeneratedFont] = useState(null);
  const [previewText, setPreviewText] = useState('The quick brown fox jumps over the lazy dog');
  const [fontSize, setFontSize] = useState([24]);
  const [confidenceThreshold, setConfidenceThreshold] = useState([70]);
  const fileInputRef = useRef(null);

  const handleFileSelect = (event) => {
    const file = event.target.files[0];
    if (file) {
      if (file.size > 10 * 1024 * 1024) {
        toast.error('File size must be less than 10MB');
        return;
      }

      const allowedTypes = ['image/jpeg', 'image/png', 'image/tiff', 'image/bmp', 'application/pdf'];
      if (!allowedTypes.includes(file.type)) {
        toast.error('Please upload a valid image file (JPEG, PNG, TIFF, BMP) or PDF');
        return;
      }

      setSelectedFile(file);
      
      if (file.type.startsWith('image/')) {
        const url = URL.createObjectURL(file);
        setPreviewUrl(url);
      } else {
        setPreviewUrl(null);
      }
      
      toast.success('File selected successfully!');
    }
  };

  const processHandwriting = async () => {
    if (!selectedFile) {
      toast.error('Please select a file first');
      return;
    }

    setIsProcessing(true);
    setProcessingProgress(0);
    
    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('confidence_threshold', confidenceThreshold[0]);

    try {
      const response = await axios.post(`${API}/process-handwriting`, formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });

      const { task_id } = response.data;
      setTaskId(task_id);
      toast.success('Processing started! This may take a few minutes...');
      
      // Poll for results
      pollForResults(task_id);
    } catch (error) {
      console.error('Processing error:', error);
      toast.error('Failed to process handwriting: ' + (error.response?.data?.detail || error.message));
      setIsProcessing(false);
    }
  };

  const pollForResults = async (taskId) => {
    let attempts = 0;
    const maxAttempts = 60; // 5 minutes max
    
    const poll = async () => {
      try {
        attempts++;
        setProcessingProgress((attempts / maxAttempts) * 100);
        
        const response = await axios.get(`${API}/results/${taskId}`);
        const results = response.data;
        
        if (results.processing_status === 'completed') {
          setExtractedCharacters(results.characters || []);
          setIsProcessing(false);
          setProcessingProgress(100);
          toast.success(`Processing completed! Found ${results.character_count} characters.`);
        } else if (results.processing_status === 'failed') {
          setIsProcessing(false);
          toast.error('Processing failed: ' + (results.error || 'Unknown error'));
        } else if (attempts < maxAttempts) {
          setTimeout(poll, 5000); // Poll every 5 seconds
        } else {
          setIsProcessing(false);
          toast.error('Processing timeout. Please try again.');
        }
      } catch (error) {
        if (error.response?.status === 404 && attempts < maxAttempts) {
          setTimeout(poll, 5000); // Continue polling if results not ready
        } else {
          setIsProcessing(false);
          toast.error('Failed to get processing results');
        }
      }
    };
    
    setTimeout(poll, 2000); // Start polling after 2 seconds
  };

  const generateFont = async () => {
    if (extractedCharacters.length === 0) {
      toast.error('No characters to generate font from');
      return;
    }

    try {
      const response = await axios.post(`${API}/generate-font`, {
        task_id: taskId,
        characters: extractedCharacters.filter(char => char.ocr.is_reliable)
      });

      setGeneratedFont(response.data);
      toast.success('Font generated successfully!');
    } catch (error) {
      console.error('Font generation error:', error);
      toast.error('Failed to generate font: ' + (error.response?.data?.detail || error.message));
    }
  };

  const exportPDF = async () => {
    if (!generatedFont) {
      toast.error('Please generate a font first');
      return;
    }

    try {
      const response = await axios.post(`${API}/export-pdf`, {
        text: previewText,
        font_data: generatedFont,
        font_size: fontSize[0]
      }, {
        responseType: 'blob'
      });

      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', 'handwriting-document.pdf');
      document.body.appendChild(link);
      link.click();
      link.remove();
      
      toast.success('PDF exported successfully!');
    } catch (error) {
      console.error('PDF export error:', error);
      toast.error('Failed to export PDF');
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-indigo-100">
      {/* Hero Section */}
      <div className="relative overflow-hidden bg-gradient-to-r from-indigo-600 via-purple-600 to-pink-600 text-white">
        <div className="absolute inset-0 bg-black/20"></div>
        <div className="relative container mx-auto px-6 py-16">
          <div className="max-w-4xl mx-auto text-center">
            <div className="flex items-center justify-center mb-6">
              <Wand2 className="w-12 h-12 mr-4" />
              <h1 className="text-5xl font-bold bg-gradient-to-r from-white to-purple-200 bg-clip-text text-transparent">
                Fontify
              </h1>
            </div>
            <p className="text-xl opacity-90 mb-8 leading-relaxed">
              Transform your handwriting into beautiful digital fonts. Upload a sample, extract characters, and create personalized fonts for documents.
            </p>
            <div className="flex flex-wrap gap-4 justify-center">
              <Badge variant="secondary" className="px-4 py-2 text-sm bg-white/20 text-white border-white/30">
                <Sparkles className="w-4 h-4 mr-2" />
                AI-Powered OCR
              </Badge>
              <Badge variant="secondary" className="px-4 py-2 text-sm bg-white/20 text-white border-white/30">
                <Type className="w-4 h-4 mr-2" />
                Custom Fonts
              </Badge>
              <Badge variant="secondary" className="px-4 py-2 text-sm bg-white/20 text-white border-white/30">
                <FileText className="w-4 h-4 mr-2" />
                PDF Export
              </Badge>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="container mx-auto px-6 py-12">
        <Tabs defaultValue="upload" className="max-w-6xl mx-auto">
          <TabsList className="grid grid-cols-4 w-full mb-8 bg-white/70 backdrop-blur-sm shadow-lg">
            <TabsTrigger value="upload" className="flex items-center gap-2">
              <Upload className="w-4 h-4" />
              Upload Sample
            </TabsTrigger>
            <TabsTrigger value="extract" className="flex items-center gap-2">
              <Settings className="w-4 h-4" />
              Extract Characters
            </TabsTrigger>
            <TabsTrigger value="preview" className="flex items-center gap-2">
              <Eye className="w-4 h-4" />
              Font Preview
            </TabsTrigger>
            <TabsTrigger value="export" className="flex items-center gap-2">
              <Download className="w-4 h-4" />
              Export Document
            </TabsTrigger>
          </TabsList>

          {/* Upload Tab */}
          <TabsContent value="upload" className="space-y-6">
            <Card className="shadow-xl bg-white/80 backdrop-blur-sm border-0">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-2xl">
                  <Upload className="w-6 h-6 text-indigo-600" />
                  Upload Handwriting Sample
                </CardTitle>
                <CardDescription className="text-lg">
                  Upload a clear image of your handwriting containing letters A-Z, numbers, and symbols
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
                  <div className="space-y-4">
                    <Label htmlFor="file-upload" className="text-lg font-medium">Choose File</Label>
                    <div 
                      className="border-2 border-dashed border-indigo-300 rounded-lg p-8 text-center hover:border-indigo-400 transition-colors cursor-pointer bg-gradient-to-b from-indigo-50 to-white"
                      onClick={() => fileInputRef.current?.click()}
                    >
                      <Upload className="w-12 h-12 mx-auto mb-4 text-indigo-500" />
                      <p className="text-lg font-medium text-gray-700 mb-2">
                        {selectedFile ? selectedFile.name : 'Click to upload or drag and drop'}
                      </p>
                      <p className="text-sm text-gray-500">
                        JPEG, PNG, TIFF, BMP, or PDF (max 10MB)
                      </p>
                    </div>
                    <Input
                      ref={fileInputRef}
                      type="file"
                      accept="image/*,.pdf"
                      onChange={handleFileSelect}
                      className="hidden"
                    />
                    
                    <div className="space-y-4">
                      <Label className="text-lg font-medium">Processing Settings</Label>
                      <div className="space-y-2">
                        <Label className="text-sm">Confidence Threshold: {confidenceThreshold[0]}%</Label>
                        <Slider
                          value={confidenceThreshold}
                          onValueChange={setConfidenceThreshold}
                          max={100}
                          min={50}
                          step={5}
                          className="w-full"
                        />
                        <p className="text-xs text-gray-500">Higher values filter out uncertain character recognitions</p>
                      </div>
                    </div>
                  </div>
                  
                  <div className="space-y-4">
                    <Label className="text-lg font-medium">Preview</Label>
                    {previewUrl ? (
                      <div className="rounded-lg overflow-hidden border shadow-lg">
                        <img 
                          src={previewUrl} 
                          alt="Handwriting preview" 
                          className="w-full h-64 object-cover"
                        />
                      </div>
                    ) : (
                      <div className="h-64 rounded-lg border-2 border-dashed border-gray-300 flex items-center justify-center bg-gray-50">
                        <div className="text-center">
                          <FileText className="w-12 h-12 mx-auto mb-2 text-gray-400" />
                          <p className="text-gray-500">File preview will appear here</p>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
                
                {selectedFile && (
                  <div className="pt-4">
                    <Button 
                      onClick={processHandwriting}
                      disabled={isProcessing}
                      className="w-full py-3 text-lg bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-700 hover:to-purple-700 shadow-lg"
                    >
                      {isProcessing ? (
                        <>
                          <Settings className="w-5 h-5 mr-2 animate-spin" />
                          Processing... {Math.round(processingProgress)}%
                        </>
                      ) : (
                        <>
                          <Wand2 className="w-5 h-5 mr-2" />
                          Extract Characters from Handwriting
                        </>
                      )}
                    </Button>
                    {isProcessing && (
                      <Progress value={processingProgress} className="mt-4" />
                    )}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Sample Images */}
            <Card className="shadow-xl bg-white/80 backdrop-blur-sm border-0">
              <CardHeader>
                <CardTitle className="text-xl">Tips for Best Results</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                  <div className="text-center space-y-2">
                    <img 
                      src="https://images.unsplash.com/photo-1588451658749-a65f4fc8763e?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2NzV8MHwxfHNlYXJjaHw0fHxoYW5kd3JpdGluZ3xlbnwwfHx8fDE3NTY3MDk0NzZ8MA&ixlib=rb-4.1.0&q=85" 
                      alt="Clear handwriting" 
                      className="w-full h-32 object-cover rounded-lg shadow-md"
                    />
                    <p className="text-sm font-medium">Use clear, legible handwriting</p>
                  </div>
                  <div className="text-center space-y-2">
                    <img 
                      src="https://images.unsplash.com/photo-1566978862346-73282aa378a4?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NDk1Nzd8MHwxfHNlYXJjaHwxfHxmb250fGVufDB8fHx8MTc1NjcwOTQ4NXww&ixlib=rb-4.1.0&q=85" 
                      alt="Good lighting" 
                      className="w-full h-32 object-cover rounded-lg shadow-md"
                    />
                    <p className="text-sm font-medium">Ensure good lighting and contrast</p>
                  </div>
                  <div className="text-center space-y-2">
                    <img 
                      src="https://images.unsplash.com/photo-1522896696058-236b2f7fb361?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NDk1Nzd8MHwxfHNlYXJjaHwzfHxmb250fGVufDB8fHx8MTc1NjcwOTQ4NXww&ixlib=rb-4.1.0&q=85" 
                      alt="All characters" 
                      className="w-full h-32 object-cover rounded-lg shadow-md"
                    />
                    <p className="text-sm font-medium">Include all letters and numbers</p>
                  </div>
                  <div className="text-center space-y-2">
                    <img 
                      src="https://images.pexels.com/photos/261763/pexels-photo-261763.jpeg" 
                      alt="Flat surface" 
                      className="w-full h-32 object-cover rounded-lg shadow-md"
                    />
                    <p className="text-sm font-medium">Write on a flat, clean surface</p>
                  </div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Extract Tab */}
          <TabsContent value="extract" className="space-y-6">
            <Card className="shadow-xl bg-white/80 backdrop-blur-sm border-0">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-2xl">
                  <Settings className="w-6 h-6 text-indigo-600" />
                  Extracted Characters
                </CardTitle>
                <CardDescription className="text-lg">
                  Review and validate the characters extracted from your handwriting
                </CardDescription>
              </CardHeader>
              <CardContent>
                {extractedCharacters.length > 0 ? (
                  <div className="space-y-6">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-4">
                        <Badge variant="outline" className="px-3 py-1">
                          Total: {extractedCharacters.length}
                        </Badge>
                        <Badge variant="outline" className="px-3 py-1 bg-green-50 text-green-700 border-green-200">
                          Reliable: {extractedCharacters.filter(char => char.ocr.is_reliable).length}
                        </Badge>
                      </div>
                      <Button 
                        onClick={generateFont}
                        className="bg-gradient-to-r from-green-600 to-emerald-600 hover:from-green-700 hover:to-emerald-700"
                      >
                        <Type className="w-4 h-4 mr-2" />
                        Generate Font
                      </Button>
                    </div>
                    
                    <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-4">
                      {extractedCharacters.map((char, index) => (
                        <div 
                          key={char.id} 
                          className={`p-3 rounded-lg border-2 text-center ${
                            char.ocr.is_reliable 
                              ? 'border-green-200 bg-green-50' 
                              : 'border-red-200 bg-red-50'
                          }`}
                        >
                          {char.image_base64 && (
                            <img 
                              src={`data:image/png;base64,${char.image_base64}`}
                              alt={`Character ${char.ocr.text}`}
                              className="w-12 h-12 mx-auto mb-2 bg-white rounded border"
                            />
                          )}
                          <p className="font-mono text-lg font-bold">{char.ocr.text || '?'}</p>
                          <p className="text-xs text-gray-500">{Math.round(char.ocr.confidence)}%</p>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="text-center py-12">
                    <Settings className="w-16 h-16 mx-auto mb-4 text-gray-400" />
                    <p className="text-xl text-gray-600 mb-2">No characters extracted yet</p>
                    <p className="text-gray-500">Upload and process a handwriting sample first</p>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* Preview Tab */}
          <TabsContent value="preview" className="space-y-6">
            <Card className="shadow-xl bg-white/80 backdrop-blur-sm border-0">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-2xl">
                  <Eye className="w-6 h-6 text-indigo-600" />
                  Font Preview
                </CardTitle>
                <CardDescription className="text-lg">
                  Type text to see how it looks in your custom handwriting font
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                  <div className="lg:col-span-1 space-y-4">
                    <div>
                      <Label className="text-sm font-medium">Preview Text</Label>
                      <Textarea
                        value={previewText}
                        onChange={(e) => setPreviewText(e.target.value)}
                        placeholder="Type text to preview..."
                        className="mt-2 min-h-[120px]"
                      />
                    </div>
                    
                    <div>
                      <Label className="text-sm font-medium">
                        Font Size: {fontSize[0]}px
                      </Label>
                      <Slider
                        value={fontSize}
                        onValueChange={setFontSize}
                        max={72}
                        min={12}
                        step={2}
                        className="mt-2"
                      />
                    </div>
                  </div>
                  
                  <div className="lg:col-span-2">
                    <Label className="text-sm font-medium">Preview</Label>
                    <div className="mt-2 p-6 bg-white border rounded-lg shadow-inner min-h-[200px] flex items-center justify-center">
                      {generatedFont ? (
                        <div 
                          style={{ 
                            fontSize: `${fontSize[0]}px`,
                            fontFamily: generatedFont.font_family || 'serif',
                            lineHeight: 1.4
                          }}
                          className="text-gray-800 text-center"
                        >
                          {previewText}
                        </div>
                      ) : (
                        <div className="text-center text-gray-500">
                          <Type className="w-12 h-12 mx-auto mb-2" />
                          <p>Generate a font to see preview</p>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Export Tab */}
          <TabsContent value="export" className="space-y-6">
            <Card className="shadow-xl bg-white/80 backdrop-blur-sm border-0">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-2xl">
                  <Download className="w-6 h-6 text-indigo-600" />
                  Export Document
                </CardTitle>
                <CardDescription className="text-lg">
                  Download your text as a PDF using your custom handwriting font
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                {generatedFont ? (
                  <div className="space-y-4">
                    <div className="p-4 bg-green-50 border border-green-200 rounded-lg">
                      <h3 className="font-medium text-green-800 mb-2">Font Ready!</h3>
                      <p className="text-green-700 text-sm">
                        Your custom font "{generatedFont.font_name}" is ready for export.
                      </p>
                    </div>
                    
                    <div className="flex gap-4">
                      <Button 
                        onClick={exportPDF}
                        className="bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700"
                      >
                        <FileText className="w-4 h-4 mr-2" />
                        Export as PDF
                      </Button>
                      
                      {generatedFont.download_url && (
                        <Button 
                          variant="outline"
                          onClick={() => window.open(generatedFont.download_url, '_blank')}
                        >
                          <Download className="w-4 h-4 mr-2" />
                          Download Font File
                        </Button>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="text-center py-12">
                    <Download className="w-16 h-16 mx-auto mb-4 text-gray-400" />
                    <p className="text-xl text-gray-600 mb-2">No font generated yet</p>
                    <p className="text-gray-500">Process handwriting and generate a font first</p>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}

export default App;