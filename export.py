"""
Data Export Capabilities
Supports: CSV, JSON, Excel, Webhooks, API
Features: Streaming, compression, scheduling
"""

import asyncio
import csv
import gzip
import io
import json
import logging
import os
import time
from enum import Enum
from typing import Optional, Dict, List, Any, Union, AsyncGenerator
from dataclasses import dataclass, field, asdict
from pathlib import Path
from datetime import datetime

logger = logging.getLogger(__name__)


class ExportFormat(Enum):
    """Supported export formats"""
    JSON = "json"
    JSON_LINES = "jsonl"
    CSV = "csv"
    EXCEL = "xlsx"
    PARQUET = "parquet"
    MARKDOWN = "markdown"
    HTML = "html"


@dataclass
class ExportConfig:
    """Export configuration"""
    format: ExportFormat = ExportFormat.JSON
    output_path: Optional[str] = None
    
    # Compression
    compress: bool = False
    compression_level: int = 6
    
    # CSV options
    csv_delimiter: str = ","
    csv_quoting: int = csv.QUOTE_MINIMAL
    include_headers: bool = True
    
    # JSON options
    json_indent: Optional[int] = 2
    json_ensure_ascii: bool = False
    
    # Field selection
    include_fields: Optional[List[str]] = None
    exclude_fields: Optional[List[str]] = None
    
    # Webhook options
    webhook_url: Optional[str] = None
    webhook_headers: Dict[str, str] = field(default_factory=dict)
    webhook_batch_size: int = 100
    
    # Streaming
    stream_chunk_size: int = 1000


@dataclass
class ExportResult:
    """Result of an export operation"""
    success: bool
    format: ExportFormat
    output_path: Optional[str] = None
    records_exported: int = 0
    file_size: int = 0
    duration: float = 0.0
    error: Optional[str] = None


class DataExporter:
    """
    Export crawled data to various formats
    """
    
    def __init__(self, config: Optional[ExportConfig] = None):
        self.config = config or ExportConfig()
        self._session = None
    
    async def __aenter__(self):
        import aiohttp
        self._session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._session:
            await self._session.close()
    
    def _filter_fields(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Filter record fields based on config"""
        if self.config.include_fields:
            record = {k: v for k, v in record.items() if k in self.config.include_fields}
        
        if self.config.exclude_fields:
            record = {k: v for k, v in record.items() if k not in self.config.exclude_fields}
        
        return record
    
    def _flatten_dict(
        self,
        d: Dict[str, Any],
        parent_key: str = "",
        sep: str = "_"
    ) -> Dict[str, Any]:
        """Flatten nested dictionary for CSV export"""
        items = []
        for k, v in d.items():
            new_key = f"{parent_key}{sep}{k}" if parent_key else k
            if isinstance(v, dict):
                items.extend(self._flatten_dict(v, new_key, sep).items())
            elif isinstance(v, list):
                items.append((new_key, json.dumps(v)))
            else:
                items.append((new_key, v))
        return dict(items)
    
    async def export(
        self,
        data: List[Dict[str, Any]],
        format: Optional[ExportFormat] = None,
        output_path: Optional[str] = None,
        **kwargs
    ) -> ExportResult:
        """
        Export data to specified format
        
        Args:
            data: List of records to export
            format: Export format (overrides config)
            output_path: Output file path (overrides config)
            **kwargs: Additional format-specific options
        
        Returns:
            ExportResult with status and details
        """
        start_time = time.time()
        fmt = format or self.config.format
        path = output_path or self.config.output_path
        
        try:
            # Filter fields
            filtered_data = [self._filter_fields(record) for record in data]
            
            if fmt == ExportFormat.JSON:
                result = await self._export_json(filtered_data, path)
            elif fmt == ExportFormat.JSON_LINES:
                result = await self._export_jsonl(filtered_data, path)
            elif fmt == ExportFormat.CSV:
                result = await self._export_csv(filtered_data, path)
            elif fmt == ExportFormat.EXCEL:
                result = await self._export_excel(filtered_data, path)
            elif fmt == ExportFormat.PARQUET:
                result = await self._export_parquet(filtered_data, path)
            elif fmt == ExportFormat.MARKDOWN:
                result = await self._export_markdown(filtered_data, path)
            elif fmt == ExportFormat.HTML:
                result = await self._export_html(filtered_data, path)
            else:
                raise ValueError(f"Unsupported format: {fmt}")
            
            result.duration = time.time() - start_time
            return result
            
        except Exception as e:
            logger.error(f"Export error: {e}")
            return ExportResult(
                success=False,
                format=fmt,
                error=str(e),
                duration=time.time() - start_time
            )
    
    async def _export_json(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to JSON"""
        content = json.dumps(
            data,
            indent=self.config.json_indent,
            ensure_ascii=self.config.json_ensure_ascii,
            default=str
        )
        
        if path:
            if self.config.compress:
                path = f"{path}.gz"
                with gzip.open(path, "wt", compresslevel=self.config.compression_level) as f:
                    f.write(content)
            else:
                with open(path, "w") as f:
                    f.write(content)
            
            file_size = os.path.getsize(path)
        else:
            file_size = len(content.encode())
        
        return ExportResult(
            success=True,
            format=ExportFormat.JSON,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def _export_jsonl(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to JSON Lines"""
        lines = [json.dumps(record, ensure_ascii=False, default=str) for record in data]
        content = "\n".join(lines)
        
        if path:
            if self.config.compress:
                path = f"{path}.gz"
                with gzip.open(path, "wt", compresslevel=self.config.compression_level) as f:
                    f.write(content)
            else:
                with open(path, "w") as f:
                    f.write(content)
            
            file_size = os.path.getsize(path)
        else:
            file_size = len(content.encode())
        
        return ExportResult(
            success=True,
            format=ExportFormat.JSON_LINES,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def _export_csv(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to CSV"""
        if not data:
            return ExportResult(
                success=True,
                format=ExportFormat.CSV,
                records_exported=0
            )
        
        # Flatten nested dicts
        flat_data = [self._flatten_dict(record) for record in data]
        
        # Get all unique keys
        all_keys = set()
        for record in flat_data:
            all_keys.update(record.keys())
        fieldnames = sorted(all_keys)
        
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=fieldnames,
            delimiter=self.config.csv_delimiter,
            quoting=self.config.csv_quoting,
            extrasaction="ignore"
        )
        
        if self.config.include_headers:
            writer.writeheader()
        
        writer.writerows(flat_data)
        content = output.getvalue()
        
        if path:
            if self.config.compress:
                path = f"{path}.gz"
                with gzip.open(path, "wt", compresslevel=self.config.compression_level) as f:
                    f.write(content)
            else:
                with open(path, "w", newline="") as f:
                    f.write(content)
            
            file_size = os.path.getsize(path)
        else:
            file_size = len(content.encode())
        
        return ExportResult(
            success=True,
            format=ExportFormat.CSV,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def _export_excel(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to Excel"""
        try:
            import openpyxl
            from openpyxl import Workbook
        except ImportError:
            raise ImportError("openpyxl required: pip install openpyxl")
        
        if not path:
            path = f"export_{int(time.time())}.xlsx"
        
        # Flatten data
        flat_data = [self._flatten_dict(record) for record in data]
        
        # Get all keys
        all_keys = set()
        for record in flat_data:
            all_keys.update(record.keys())
        fieldnames = sorted(all_keys)
        
        # Create workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Crawl Data"
        
        # Write headers
        if self.config.include_headers:
            for col, header in enumerate(fieldnames, 1):
                ws.cell(row=1, column=col, value=header)
        
        # Write data
        start_row = 2 if self.config.include_headers else 1
        for row_idx, record in enumerate(flat_data, start_row):
            for col_idx, key in enumerate(fieldnames, 1):
                value = record.get(key, "")
                # Convert complex types to string
                if isinstance(value, (dict, list)):
                    value = json.dumps(value)
                ws.cell(row=row_idx, column=col_idx, value=value)
        
        wb.save(path)
        file_size = os.path.getsize(path)
        
        return ExportResult(
            success=True,
            format=ExportFormat.EXCEL,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def _export_parquet(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to Parquet"""
        try:
            import pandas as pd
        except ImportError:
            raise ImportError("pandas required: pip install pandas pyarrow")
        
        if not path:
            path = f"export_{int(time.time())}.parquet"
        
        # Flatten data
        flat_data = [self._flatten_dict(record) for record in data]
        
        df = pd.DataFrame(flat_data)
        df.to_parquet(path, compression="snappy" if self.config.compress else None)
        
        file_size = os.path.getsize(path)
        
        return ExportResult(
            success=True,
            format=ExportFormat.PARQUET,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def _export_markdown(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to Markdown table"""
        if not data:
            return ExportResult(
                success=True,
                format=ExportFormat.MARKDOWN,
                records_exported=0
            )
        
        # Flatten data
        flat_data = [self._flatten_dict(record) for record in data]
        
        # Get all keys
        all_keys = set()
        for record in flat_data:
            all_keys.update(record.keys())
        fieldnames = sorted(all_keys)
        
        # Build markdown table
        lines = []
        
        # Header
        lines.append("| " + " | ".join(fieldnames) + " |")
        lines.append("| " + " | ".join(["---"] * len(fieldnames)) + " |")
        
        # Data rows
        for record in flat_data:
            values = []
            for key in fieldnames:
                value = record.get(key, "")
                # Escape pipe characters and truncate long values
                value = str(value).replace("|", "\\|")[:100]
                values.append(value)
            lines.append("| " + " | ".join(values) + " |")
        
        content = "\n".join(lines)
        
        if path:
            with open(path, "w") as f:
                f.write(content)
            file_size = os.path.getsize(path)
        else:
            file_size = len(content.encode())
        
        return ExportResult(
            success=True,
            format=ExportFormat.MARKDOWN,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def _export_html(
        self,
        data: List[Dict],
        path: Optional[str]
    ) -> ExportResult:
        """Export to HTML table"""
        if not data:
            return ExportResult(
                success=True,
                format=ExportFormat.HTML,
                records_exported=0
            )
        
        # Flatten data
        flat_data = [self._flatten_dict(record) for record in data]
        
        # Get all keys
        all_keys = set()
        for record in flat_data:
            all_keys.update(record.keys())
        fieldnames = sorted(all_keys)
        
        # Build HTML
        html_parts = [
            "<!DOCTYPE html>",
            "<html>",
            "<head>",
            "<meta charset='utf-8'>",
            "<title>Crawl4AI Pro Export</title>",
            "<style>",
            "table { border-collapse: collapse; width: 100%; }",
            "th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }",
            "th { background-color: #4CAF50; color: white; }",
            "tr:nth-child(even) { background-color: #f2f2f2; }",
            "tr:hover { background-color: #ddd; }",
            "</style>",
            "</head>",
            "<body>",
            f"<h1>Crawl4AI Pro Export ({len(data)} records)</h1>",
            f"<p>Generated: {datetime.now().isoformat()}</p>",
            "<table>",
            "<thead><tr>",
        ]
        
        # Headers
        for field in fieldnames:
            html_parts.append(f"<th>{field}</th>")
        html_parts.append("</tr></thead>")
        
        # Body
        html_parts.append("<tbody>")
        for record in flat_data:
            html_parts.append("<tr>")
            for field in fieldnames:
                value = record.get(field, "")
                # Escape HTML and truncate
                value = str(value).replace("<", "&lt;").replace(">", "&gt;")[:200]
                html_parts.append(f"<td>{value}</td>")
            html_parts.append("</tr>")
        
        html_parts.extend([
            "</tbody>",
            "</table>",
            "</body>",
            "</html>"
        ])
        
        content = "\n".join(html_parts)
        
        if path:
            with open(path, "w") as f:
                f.write(content)
            file_size = os.path.getsize(path)
        else:
            file_size = len(content.encode())
        
        return ExportResult(
            success=True,
            format=ExportFormat.HTML,
            output_path=path,
            records_exported=len(data),
            file_size=file_size
        )
    
    async def send_to_webhook(
        self,
        data: List[Dict[str, Any]],
        webhook_url: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        batch_size: Optional[int] = None
    ) -> ExportResult:
        """
        Send data to a webhook endpoint
        
        Args:
            data: Data to send
            webhook_url: Webhook URL (overrides config)
            headers: HTTP headers (overrides config)
            batch_size: Records per request (overrides config)
        
        Returns:
            ExportResult with status
        """
        start_time = time.time()
        url = webhook_url or self.config.webhook_url
        hdrs = headers or self.config.webhook_headers
        batch = batch_size or self.config.webhook_batch_size
        
        if not url:
            return ExportResult(
                success=False,
                format=ExportFormat.JSON,
                error="No webhook URL configured"
            )
        
        if not self._session:
            import aiohttp
            self._session = aiohttp.ClientSession()
        
        total_sent = 0
        errors = []
        
        # Send in batches
        for i in range(0, len(data), batch):
            batch_data = data[i:i + batch]
            
            try:
                async with self._session.post(
                    url,
                    json={
                        "data": batch_data,
                        "batch_index": i // batch,
                        "total_records": len(data),
                        "timestamp": datetime.now().isoformat()
                    },
                    headers={
                        "Content-Type": "application/json",
                        **hdrs
                    }
                ) as response:
                    if response.status == 200:
                        total_sent += len(batch_data)
                    else:
                        errors.append(f"Batch {i // batch}: HTTP {response.status}")
                        
            except Exception as e:
                errors.append(f"Batch {i // batch}: {str(e)}")
        
        return ExportResult(
            success=len(errors) == 0,
            format=ExportFormat.JSON,
            records_exported=total_sent,
            duration=time.time() - start_time,
            error="; ".join(errors) if errors else None
        )
    
    async def stream_export(
        self,
        data_generator: AsyncGenerator[Dict, None],
        format: ExportFormat = ExportFormat.JSON_LINES,
        output_path: Optional[str] = None
    ) -> ExportResult:
        """
        Stream export for large datasets
        
        Args:
            data_generator: Async generator yielding records
            format: Export format (JSON_LINES recommended for streaming)
            output_path: Output file path
        
        Returns:
            ExportResult with status
        """
        start_time = time.time()
        records_count = 0
        
        if not output_path:
            output_path = f"stream_export_{int(time.time())}.jsonl"
        
        try:
            with open(output_path, "w") as f:
                async for record in data_generator:
                    filtered = self._filter_fields(record)
                    
                    if format == ExportFormat.JSON_LINES:
                        f.write(json.dumps(filtered, ensure_ascii=False, default=str))
                        f.write("\n")
                    elif format == ExportFormat.CSV:
                        # For CSV, we'd need to handle headers differently
                        flat = self._flatten_dict(filtered)
                        f.write(",".join(str(v) for v in flat.values()))
                        f.write("\n")
                    
                    records_count += 1
                    
                    # Flush periodically
                    if records_count % 1000 == 0:
                        f.flush()
            
            file_size = os.path.getsize(output_path)
            
            return ExportResult(
                success=True,
                format=format,
                output_path=output_path,
                records_exported=records_count,
                file_size=file_size,
                duration=time.time() - start_time
            )
            
        except Exception as e:
            return ExportResult(
                success=False,
                format=format,
                error=str(e),
                duration=time.time() - start_time
            )