"""
Multi-Modal & Advanced Data Extraction
Features: Image analysis, video transcription, PDF extraction, structured data
"""

import asyncio
import base64
import json
import logging
import os
import re
import tempfile
from enum import Enum
from typing import Optional, Dict, List, Any, Union
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
from pathlib import Path

logger = logging.getLogger(__name__)


class MediaType(Enum):
    """Supported media types"""
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"
    PDF = "pdf"
    DOCUMENT = "document"


@dataclass
class ExtractionSchema:
    """Schema for structured data extraction"""
    name: str
    fields: Dict[str, Dict[str, Any]]  # field_name -> {type, required, description}
    
    # Optional settings
    allow_extra_fields: bool = True
    strict_validation: bool = False
    
    def to_json_schema(self) -> Dict[str, Any]:
        """Convert to JSON Schema format"""
        properties = {}
        required = []
        
        for field_name, field_config in self.fields.items():
            field_type = field_config.get("type", "string")
            
            # Map to JSON Schema types
            type_mapping = {
                "string": "string",
                "str": "string",
                "int": "integer",
                "integer": "integer",
                "float": "number",
                "number": "number",
                "bool": "boolean",
                "boolean": "boolean",
                "list": "array",
                "array": "array",
                "dict": "object",
                "object": "object"
            }
            
            json_type = type_mapping.get(field_type, "string")
            
            properties[field_name] = {
                "type": json_type,
                "description": field_config.get("description", "")
            }
            
            if field_config.get("required", False):
                required.append(field_name)
        
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": self.allow_extra_fields
        }
    
    def validate(self, data: Dict[str, Any]) -> List[str]:
        """Validate data against schema, return list of errors"""
        errors = []
        
        for field_name, field_config in self.fields.items():
            if field_config.get("required", False) and field_name not in data:
                errors.append(f"Missing required field: {field_name}")
        
        if not self.allow_extra_fields:
            for key in data:
                if key not in self.fields:
                    errors.append(f"Unexpected field: {key}")
        
        return errors


@dataclass
class ExtractedMedia:
    """Extracted media item"""
    url: str
    media_type: MediaType
    local_path: Optional[str] = None
    
    # Analysis results
    description: Optional[str] = None
    transcription: Optional[str] = None
    extracted_text: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # Processing status
    processed: bool = False
    error: Optional[str] = None


@dataclass
class ExtractionResult:
    """Result of data extraction"""
    url: str
    success: bool
    
    # Extracted content
    structured_data: Dict[str, Any] = field(default_factory=dict)
    raw_text: str = ""
    markdown: str = ""
    
    # Media
    images: List[ExtractedMedia] = field(default_factory=list)
    videos: List[ExtractedMedia] = field(default_factory=list)
    pdfs: List[ExtractedMedia] = field(default_factory=list)
    
    # Metadata
    title: str = ""
    description: str = ""
    keywords: List[str] = field(default_factory=list)
    
    # Schema validation
    schema_errors: List[str] = field(default_factory=list)
    
    # Error
    error: Optional[str] = None


class VisionAnalyzer:
    """Analyze images using vision LLM"""
    
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        base_url: Optional[str] = None
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url or "https://api.openai.com/v1"
        self._session = None
    
    async def _get_session(self):
        if self._session is None:
            import aiohttp
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def analyze_image(
        self,
        image_url: Optional[str] = None,
        image_base64: Optional[str] = None,
        prompt: str = "Describe this image in detail."
    ) -> str:
        """Analyze an image using vision LLM"""
        session = await self._get_session()
        
        # Build image content
        if image_url:
            image_content = {
                "type": "image_url",
                "image_url": {"url": image_url}
            }
        elif image_base64:
            image_content = {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}
            }
        else:
            raise ValueError("Either image_url or image_base64 required")
        
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    image_content
                ]
            }
        ]
        
        async with session.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": self.model,
                "messages": messages,
                "max_tokens": 1000
            }
        ) as response:
            data = await response.json()
            return data["choices"][0]["message"]["content"]
    
    async def extract_text_from_image(self, image_url: str) -> str:
        """Extract text/OCR from image"""
        return await self.analyze_image(
            image_url=image_url,
            prompt="Extract all text visible in this image. Return only the text, no descriptions."
        )
    
    async def close(self):
        if self._session:
            await self._session.close()
            self._session = None


class AudioTranscriber:
    """Transcribe audio/video using Whisper API"""
    
    def __init__(
        self,
        api_key: str,
        model: str = "whisper-1",
        base_url: Optional[str] = None
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url or "https://api.openai.com/v1"
        self._session = None
    
    async def _get_session(self):
        if self._session is None:
            import aiohttp
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def transcribe_file(self, file_path: str) -> str:
        """Transcribe an audio/video file"""
        session = await self._get_session()
        
        with open(file_path, "rb") as f:
            data = aiohttp.FormData()
            data.add_field("file", f, filename=os.path.basename(file_path))
            data.add_field("model", self.model)
            
            async with session.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                data=data
            ) as response:
                result = await response.json()
                return result.get("text", "")
    
    async def transcribe_url(self, url: str) -> str:
        """Download and transcribe audio from URL"""
        session = await self._get_session()
        
        # Download file
        async with session.get(url) as response:
            content = await response.read()
        
        # Save to temp file
        suffix = ".mp3" if "mp3" in url else ".mp4"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(content)
            temp_path = f.name
        
        try:
            return await self.transcribe_file(temp_path)
        finally:
            os.unlink(temp_path)
    
    async def close(self):
        if self._session:
            await self._session.close()
            self._session = None


class PDFExtractor:
    """Extract text and data from PDFs"""
    
    @staticmethod
    async def extract_text(pdf_path: str) -> str:
        """Extract text from PDF file"""
        try:
            import pypdf
            
            reader = pypdf.PdfReader(pdf_path)
            text_parts = []
            
            for page in reader.pages:
                text_parts.append(page.extract_text())
            
            return "\n\n".join(text_parts)
            
        except ImportError:
            logger.warning("pypdf not installed, trying pdfplumber")
            try:
                import pdfplumber
                
                with pdfplumber.open(pdf_path) as pdf:
                    text_parts = []
                    for page in pdf.pages:
                        text_parts.append(page.extract_text() or "")
                    return "\n\n".join(text_parts)
                    
            except ImportError:
                raise ImportError("Install pypdf or pdfplumber: pip install pypdf pdfplumber")
    
    @staticmethod
    async def extract_tables(pdf_path: str) -> List[List[List[str]]]:
        """Extract tables from PDF"""
        try:
            import pdfplumber
            
            tables = []
            with pdfplumber.open(pdf_path) as pdf:
                for page in pdf.pages:
                    page_tables = page.extract_tables()
                    tables.extend(page_tables)
            
            return tables
            
        except ImportError:
            raise ImportError("Install pdfplumber: pip install pdfplumber")
    
    @staticmethod
    async def extract_from_url(url: str) -> str:
        """Download and extract text from PDF URL"""
        import aiohttp
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                content = await response.read()
        
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(content)
            temp_path = f.name
        
        try:
            return await PDFExtractor.extract_text(temp_path)
        finally:
            os.unlink(temp_path)


class DataExtractor:
    """
    Advanced data extraction with multi-modal support
    """
    
    def __init__(
        self,
        crawl4ai_url: str = "http://localhost:11235",
        vision_analyzer: Optional[VisionAnalyzer] = None,
        audio_transcriber: Optional[AudioTranscriber] = None,
        download_media: bool = False,
        media_output_dir: str = "./media"
    ):
        self.crawl4ai_url = crawl4ai_url
        self.vision_analyzer = vision_analyzer
        self.audio_transcriber = audio_transcriber
        self.download_media = download_media
        self.media_output_dir = media_output_dir
        self._session = None
        
        if download_media:
            os.makedirs(media_output_dir, exist_ok=True)
    
    async def __aenter__(self):
        import aiohttp
        self._session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._session:
            await self._session.close()
        if self.vision_analyzer:
            await self.vision_analyzer.close()
        if self.audio_transcriber:
            await self.audio_transcriber.close()
    
    async def extract(
        self,
        url: str,
        schema: Optional[ExtractionSchema] = None,
        extract_images: bool = True,
        extract_videos: bool = False,
        extract_pdfs: bool = True,
        analyze_images: bool = False,
        transcribe_media: bool = False,
        llm_extraction: Optional[str] = None
    ) -> ExtractionResult:
        """
        Extract data from a URL with optional schema validation
        
        Args:
            url: URL to extract from
            schema: Optional extraction schema for structured data
            extract_images: Extract image URLs
            extract_videos: Extract video URLs
            extract_pdfs: Extract PDF links
            analyze_images: Use vision LLM to analyze images
            transcribe_media: Transcribe audio/video content
            llm_extraction: LLM prompt for intelligent extraction
        
        Returns:
            ExtractionResult with all extracted data
        """
        result = ExtractionResult(url=url, success=False)
        
        try:
            # Crawl the page
            crawl_data = await self._crawl_page(url)
            
            if not crawl_data:
                result.error = "Failed to crawl page"
                return result
            
            # Extract basic content
            result.raw_text = crawl_data.get("cleaned_html", "")
            result.markdown = crawl_data.get("markdown", {}).get("raw_markdown", "")
            
            # Extract metadata
            metadata = crawl_data.get("metadata", {})
            result.title = metadata.get("title", "")
            result.description = metadata.get("description", "")
            result.keywords = metadata.get("keywords", "").split(",") if metadata.get("keywords") else []
            
            # Extract structured data (JSON-LD, microdata)
            result.structured_data = await self._extract_structured_data(crawl_data)
            
            # Extract media
            if extract_images:
                result.images = await self._extract_images(crawl_data, analyze_images)
            
            if extract_videos:
                result.videos = await self._extract_videos(crawl_data, transcribe_media)
            
            if extract_pdfs:
                result.pdfs = await self._extract_pdfs(crawl_data)
            
            # LLM-powered extraction
            if llm_extraction:
                llm_data = await self._llm_extract(url, result.markdown, llm_extraction)
                result.structured_data.update(llm_data)
            
            # Schema validation
            if schema:
                result.schema_errors = schema.validate(result.structured_data)
            
            result.success = True
            
        except Exception as e:
            logger.error(f"Extraction error for {url}: {e}")
            result.error = str(e)
        
        return result
    
    async def _crawl_page(self, url: str) -> Optional[Dict]:
        """Crawl a page using Crawl4AI"""
        try:
            async with self._session.post(
                f"{self.crawl4ai_url}/crawl",
                json={"urls": [url], "priority": 10},
                headers={"Content-Type": "application/json"}
            ) as response:
                data = await response.json()
                
                if data.get("success") and data.get("results"):
                    return data["results"][0]
                return None
                
        except Exception as e:
            logger.error(f"Crawl error: {e}")
            return None
    
    async def _extract_structured_data(self, crawl_data: Dict) -> Dict[str, Any]:
        """Extract JSON-LD and other structured data"""
        structured = {}
        
        html = crawl_data.get("html", "")
        
        # Extract JSON-LD
        json_ld_pattern = r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>'
        matches = re.findall(json_ld_pattern, html, re.DOTALL | re.IGNORECASE)
        
        for match in matches:
            try:
                data = json.loads(match.strip())
                if isinstance(data, list):
                    for item in data:
                        item_type = item.get("@type", "unknown")
                        structured[f"json_ld_{item_type}"] = item
                else:
                    item_type = data.get("@type", "unknown")
                    structured[f"json_ld_{item_type}"] = data
            except json.JSONDecodeError:
                pass
        
        return structured
    
    async def _extract_images(
        self,
        crawl_data: Dict,
        analyze: bool = False
    ) -> List[ExtractedMedia]:
        """Extract images from crawl data"""
        images = []
        
        media = crawl_data.get("media", {})
        image_list = media.get("images", [])
        
        for img in image_list[:50]:  # Limit to 50 images
            url = img.get("src", "") if isinstance(img, dict) else img
            if not url:
                continue
            
            extracted = ExtractedMedia(
                url=url,
                media_type=MediaType.IMAGE,
                metadata={
                    "alt": img.get("alt", "") if isinstance(img, dict) else "",
                    "width": img.get("width") if isinstance(img, dict) else None,
                    "height": img.get("height") if isinstance(img, dict) else None
                }
            )
            
            # Download if enabled
            if self.download_media:
                try:
                    local_path = await self._download_media(url, "images")
                    extracted.local_path = local_path
                except Exception as e:
                    extracted.error = str(e)
            
            # Analyze with vision LLM
            if analyze and self.vision_analyzer:
                try:
                    description = await self.vision_analyzer.analyze_image(image_url=url)
                    extracted.description = description
                    extracted.processed = True
                except Exception as e:
                    extracted.error = str(e)
            
            images.append(extracted)
        
        return images
    
    async def _extract_videos(
        self,
        crawl_data: Dict,
        transcribe: bool = False
    ) -> List[ExtractedMedia]:
        """Extract videos from crawl data"""
        videos = []
        
        media = crawl_data.get("media", {})
        video_list = media.get("videos", [])
        
        for vid in video_list[:10]:  # Limit to 10 videos
            url = vid.get("src", "") if isinstance(vid, dict) else vid
            if not url:
                continue
            
            extracted = ExtractedMedia(
                url=url,
                media_type=MediaType.VIDEO,
                metadata=vid if isinstance(vid, dict) else {}
            )
            
            # Download if enabled
            if self.download_media:
                try:
                    local_path = await self._download_media(url, "videos")
                    extracted.local_path = local_path
                except Exception as e:
                    extracted.error = str(e)
            
            # Transcribe
            if transcribe and self.audio_transcriber:
                try:
                    if extracted.local_path:
                        transcription = await self.audio_transcriber.transcribe_file(
                            extracted.local_path
                        )
                    else:
                        transcription = await self.audio_transcriber.transcribe_url(url)
                    extracted.transcription = transcription
                    extracted.processed = True
                except Exception as e:
                    extracted.error = str(e)
            
            videos.append(extracted)
        
        return videos
    
    async def _extract_pdfs(self, crawl_data: Dict) -> List[ExtractedMedia]:
        """Extract PDF links from crawl data"""
        pdfs = []
        
        # Find PDF links
        links = crawl_data.get("links", {})
        all_links = links.get("internal", []) + links.get("external", [])
        
        for link in all_links:
            href = link.get("href", "") if isinstance(link, dict) else link
            if not href or not href.lower().endswith(".pdf"):
                continue
            
            extracted = ExtractedMedia(
                url=href,
                media_type=MediaType.PDF
            )
            
            # Download and extract text
            if self.download_media:
                try:
                    local_path = await self._download_media(href, "pdfs")
                    extracted.local_path = local_path
                    
                    # Extract text
                    text = await PDFExtractor.extract_text(local_path)
                    extracted.extracted_text = text
                    extracted.processed = True
                except Exception as e:
                    extracted.error = str(e)
            
            pdfs.append(extracted)
        
        return pdfs
    
    async def _download_media(self, url: str, subdir: str) -> str:
        """Download media file"""
        output_dir = os.path.join(self.media_output_dir, subdir)
        os.makedirs(output_dir, exist_ok=True)
        
        # Generate filename from URL
        filename = url.split("/")[-1].split("?")[0]
        if not filename:
            filename = f"media_{hash(url)}"
        
        filepath = os.path.join(output_dir, filename)
        
        async with self._session.get(url) as response:
            content = await response.read()
            with open(filepath, "wb") as f:
                f.write(content)
        
        return filepath
    
    async def _llm_extract(
        self,
        url: str,
        content: str,
        prompt: str
    ) -> Dict[str, Any]:
        """Use LLM for intelligent extraction"""
        try:
            async with self._session.post(
                f"{self.crawl4ai_url}/md",
                json={
                    "url": url,
                    "f": "llm",
                    "q": prompt
                },
                headers={"Content-Type": "application/json"}
            ) as response:
                data = await response.json()
                
                if data.get("success"):
                    # Try to parse as JSON
                    markdown = data.get("markdown", "")
                    try:
                        return json.loads(markdown)
                    except json.JSONDecodeError:
                        return {"llm_response": markdown}
                
                return {}
                
        except Exception as e:
            logger.error(f"LLM extraction error: {e}")
            return {}
    
    async def batch_extract(
        self,
        urls: List[str],
        schema: Optional[ExtractionSchema] = None,
        **kwargs
    ) -> List[ExtractionResult]:
        """Extract data from multiple URLs"""
        tasks = [self.extract(url, schema, **kwargs) for url in urls]
        return await asyncio.gather(*tasks)