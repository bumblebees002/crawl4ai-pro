"""
RAG Pipeline & Vector Store Export
Supports: Chroma, Pinecone, Weaviate, Qdrant
Features: Chunking, embeddings, semantic search
"""

import asyncio
import hashlib
import json
import logging
import os
from enum import Enum
from typing import Optional, Dict, List, Any, Union, Generator
from dataclasses import dataclass, field
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class VectorProvider(Enum):
    """Supported vector store providers"""
    CHROMA = "chroma"
    PINECONE = "pinecone"
    WEAVIATE = "weaviate"
    QDRANT = "qdrant"
    MEMORY = "memory"


class EmbeddingProvider(Enum):
    """Supported embedding providers"""
    OPENAI = "openai"
    COHERE = "cohere"
    HUGGINGFACE = "huggingface"
    LOCAL = "local"


@dataclass
class Document:
    """Document for vector storage"""
    id: str
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    embedding: Optional[List[float]] = None
    
    @classmethod
    def from_crawl_result(
        cls,
        url: str,
        content: str,
        title: str = "",
        **metadata
    ) -> "Document":
        """Create document from crawl result"""
        doc_id = hashlib.md5(f"{url}:{content[:100]}".encode()).hexdigest()
        return cls(
            id=doc_id,
            content=content,
            metadata={
                "url": url,
                "title": title,
                **metadata
            }
        )


@dataclass
class Chunk:
    """Text chunk for embedding"""
    id: str
    content: str
    document_id: str
    chunk_index: int
    metadata: Dict[str, Any] = field(default_factory=dict)
    embedding: Optional[List[float]] = None


@dataclass
class SearchResult:
    """Vector search result"""
    id: str
    content: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)


class TextChunker:
    """Split text into chunks for embedding"""
    
    def __init__(
        self,
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
        separator: str = "\n\n"
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separator = separator
    
    def chunk_text(self, text: str, document_id: str) -> List[Chunk]:
        """Split text into overlapping chunks"""
        chunks = []
        
        # Split by separator first
        paragraphs = text.split(self.separator)
        
        current_chunk = ""
        chunk_index = 0
        
        for para in paragraphs:
            # If adding this paragraph exceeds chunk size
            if len(current_chunk) + len(para) > self.chunk_size:
                if current_chunk:
                    chunk_id = f"{document_id}_{chunk_index}"
                    chunks.append(Chunk(
                        id=chunk_id,
                        content=current_chunk.strip(),
                        document_id=document_id,
                        chunk_index=chunk_index
                    ))
                    chunk_index += 1
                    
                    # Keep overlap
                    overlap_start = max(0, len(current_chunk) - self.chunk_overlap)
                    current_chunk = current_chunk[overlap_start:]
                
                # If paragraph itself is too long, split it
                if len(para) > self.chunk_size:
                    for i in range(0, len(para), self.chunk_size - self.chunk_overlap):
                        chunk_text = para[i:i + self.chunk_size]
                        chunk_id = f"{document_id}_{chunk_index}"
                        chunks.append(Chunk(
                            id=chunk_id,
                            content=chunk_text.strip(),
                            document_id=document_id,
                            chunk_index=chunk_index
                        ))
                        chunk_index += 1
                    current_chunk = ""
                else:
                    current_chunk = para
            else:
                current_chunk += self.separator + para if current_chunk else para
        
        # Don't forget the last chunk
        if current_chunk.strip():
            chunk_id = f"{document_id}_{chunk_index}"
            chunks.append(Chunk(
                id=chunk_id,
                content=current_chunk.strip(),
                document_id=document_id,
                chunk_index=chunk_index
            ))
        
        return chunks
    
    def chunk_by_sentences(
        self,
        text: str,
        document_id: str,
        sentences_per_chunk: int = 5
    ) -> List[Chunk]:
        """Split text by sentences"""
        import re
        
        # Simple sentence splitting
        sentences = re.split(r'(?<=[.!?])\s+', text)
        chunks = []
        chunk_index = 0
        
        for i in range(0, len(sentences), sentences_per_chunk):
            chunk_sentences = sentences[i:i + sentences_per_chunk]
            chunk_text = " ".join(chunk_sentences)
            
            chunk_id = f"{document_id}_{chunk_index}"
            chunks.append(Chunk(
                id=chunk_id,
                content=chunk_text.strip(),
                document_id=document_id,
                chunk_index=chunk_index
            ))
            chunk_index += 1
        
        return chunks


class BaseEmbedder(ABC):
    """Base class for embedding providers"""
    
    @abstractmethod
    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for texts"""
        pass
    
    @abstractmethod
    def get_dimension(self) -> int:
        """Get embedding dimension"""
        pass


class OpenAIEmbedder(BaseEmbedder):
    """OpenAI embeddings"""
    
    DIMENSIONS = {
        "text-embedding-3-small": 1536,
        "text-embedding-3-large": 3072,
        "text-embedding-ada-002": 1536
    }
    
    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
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
    
    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings using OpenAI API"""
        session = await self._get_session()
        
        # Batch in groups of 100
        all_embeddings = []
        batch_size = 100
        
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            
            async with session.post(
                f"{self.base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "input": batch
                }
            ) as response:
                data = await response.json()
                
                # Sort by index to maintain order
                embeddings = sorted(data["data"], key=lambda x: x["index"])
                all_embeddings.extend([e["embedding"] for e in embeddings])
        
        return all_embeddings
    
    def get_dimension(self) -> int:
        return self.DIMENSIONS.get(self.model, 1536)
    
    async def close(self):
        if self._session:
            await self._session.close()
            self._session = None


class BaseVectorStore(ABC):
    """Base class for vector stores"""
    
    @abstractmethod
    async def add(self, chunks: List[Chunk]) -> None:
        """Add chunks to vector store"""
        pass
    
    @abstractmethod
    async def search(
        self,
        query_embedding: List[float],
        top_k: int = 10,
        filter: Optional[Dict] = None
    ) -> List[SearchResult]:
        """Search for similar chunks"""
        pass
    
    @abstractmethod
    async def delete(self, ids: List[str]) -> None:
        """Delete chunks by ID"""
        pass


class ChromaVectorStore(BaseVectorStore):
    """ChromaDB vector store"""
    
    def __init__(
        self,
        collection_name: str = "crawl4ai_pro",
        persist_directory: str = "./chroma_db"
    ):
        self.collection_name = collection_name
        self.persist_directory = persist_directory
        self._client = None
        self._collection = None
    
    def _get_client(self):
        if self._client is None:
            try:
                import chromadb
                from chromadb.config import Settings
                
                self._client = chromadb.Client(Settings(
                    chroma_db_impl="duckdb+parquet",
                    persist_directory=self.persist_directory,
                    anonymized_telemetry=False
                ))
                
                self._collection = self._client.get_or_create_collection(
                    name=self.collection_name
                )
            except ImportError:
                raise ImportError("chromadb required: pip install chromadb")
        
        return self._client, self._collection
    
    async def add(self, chunks: List[Chunk]) -> None:
        """Add chunks to Chroma"""
        _, collection = self._get_client()
        
        ids = [c.id for c in chunks]
        documents = [c.content for c in chunks]
        embeddings = [c.embedding for c in chunks if c.embedding]
        metadatas = [c.metadata for c in chunks]
        
        if embeddings and len(embeddings) == len(chunks):
            collection.add(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas
            )
        else:
            collection.add(
                ids=ids,
                documents=documents,
                metadatas=metadatas
            )
        
        logger.info(f"Added {len(chunks)} chunks to Chroma")
    
    async def search(
        self,
        query_embedding: List[float],
        top_k: int = 10,
        filter: Optional[Dict] = None
    ) -> List[SearchResult]:
        """Search Chroma"""
        _, collection = self._get_client()
        
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            where=filter
        )
        
        search_results = []
        for i, doc_id in enumerate(results["ids"][0]):
            search_results.append(SearchResult(
                id=doc_id,
                content=results["documents"][0][i],
                score=1 - results["distances"][0][i] if results.get("distances") else 0,
                metadata=results["metadatas"][0][i] if results.get("metadatas") else {}
            ))
        
        return search_results
    
    async def delete(self, ids: List[str]) -> None:
        """Delete from Chroma"""
        _, collection = self._get_client()
        collection.delete(ids=ids)


class PineconeVectorStore(BaseVectorStore):
    """Pinecone vector store"""
    
    def __init__(
        self,
        api_key: str,
        environment: str,
        index_name: str = "crawl4ai-pro",
        dimension: int = 1536
    ):
        self.api_key = api_key
        self.environment = environment
        self.index_name = index_name
        self.dimension = dimension
        self._index = None
    
    def _get_index(self):
        if self._index is None:
            try:
                from pinecone import Pinecone
                
                pc = Pinecone(api_key=self.api_key)
                
                # Create index if not exists
                if self.index_name not in pc.list_indexes().names():
                    pc.create_index(
                        name=self.index_name,
                        dimension=self.dimension,
                        metric="cosine"
                    )
                
                self._index = pc.Index(self.index_name)
                
            except ImportError:
                raise ImportError("pinecone-client required: pip install pinecone-client")
        
        return self._index
    
    async def add(self, chunks: List[Chunk]) -> None:
        """Add chunks to Pinecone"""
        index = self._get_index()
        
        vectors = []
        for chunk in chunks:
            if chunk.embedding:
                vectors.append({
                    "id": chunk.id,
                    "values": chunk.embedding,
                    "metadata": {
                        "content": chunk.content[:1000],  # Pinecone metadata limit
                        **chunk.metadata
                    }
                })
        
        # Batch upsert
        batch_size = 100
        for i in range(0, len(vectors), batch_size):
            batch = vectors[i:i + batch_size]
            index.upsert(vectors=batch)
        
        logger.info(f"Added {len(vectors)} chunks to Pinecone")
    
    async def search(
        self,
        query_embedding: List[float],
        top_k: int = 10,
        filter: Optional[Dict] = None
    ) -> List[SearchResult]:
        """Search Pinecone"""
        index = self._get_index()
        
        results = index.query(
            vector=query_embedding,
            top_k=top_k,
            filter=filter,
            include_metadata=True
        )
        
        search_results = []
        for match in results["matches"]:
            search_results.append(SearchResult(
                id=match["id"],
                content=match["metadata"].get("content", ""),
                score=match["score"],
                metadata=match["metadata"]
            ))
        
        return search_results
    
    async def delete(self, ids: List[str]) -> None:
        """Delete from Pinecone"""
        index = self._get_index()
        index.delete(ids=ids)


class RAGPipeline:
    """
    Complete RAG pipeline for crawled content
    """
    
    def __init__(
        self,
        embedder: BaseEmbedder,
        vector_store: BaseVectorStore,
        chunker: Optional[TextChunker] = None
    ):
        self.embedder = embedder
        self.vector_store = vector_store
        self.chunker = chunker or TextChunker()
    
    async def ingest_document(
        self,
        document: Document,
        chunk: bool = True
    ) -> int:
        """
        Ingest a document into the vector store
        
        Args:
            document: Document to ingest
            chunk: Whether to chunk the document
        
        Returns:
            Number of chunks ingested
        """
        if chunk:
            chunks = self.chunker.chunk_text(document.content, document.id)
        else:
            chunks = [Chunk(
                id=document.id,
                content=document.content,
                document_id=document.id,
                chunk_index=0,
                metadata=document.metadata
            )]
        
        # Add document metadata to chunks
        for c in chunks:
            c.metadata.update(document.metadata)
        
        # Generate embeddings
        texts = [c.content for c in chunks]
        embeddings = await self.embedder.embed(texts)
        
        for i, chunk in enumerate(chunks):
            chunk.embedding = embeddings[i]
        
        # Store in vector store
        await self.vector_store.add(chunks)
        
        return len(chunks)
    
    async def ingest_crawl_results(
        self,
        results: List[Dict[str, Any]]
    ) -> int:
        """Ingest multiple crawl results"""
        total_chunks = 0
        
        for result in results:
            url = result.get("url", "")
            content = result.get("markdown", {}).get("raw_markdown", "")
            title = result.get("metadata", {}).get("title", "")
            
            if not content:
                continue
            
            document = Document.from_crawl_result(
                url=url,
                content=content,
                title=title,
                crawled_at=result.get("timestamp")
            )
            
            chunks = await self.ingest_document(document)
            total_chunks += chunks
        
        return total_chunks
    
    async def search(
        self,
        query: str,
        top_k: int = 10,
        filter: Optional[Dict] = None
    ) -> List[SearchResult]:
        """
        Search for relevant content
        
        Args:
            query: Search query
            top_k: Number of results
            filter: Optional metadata filter
        
        Returns:
            List of search results
        """
        # Embed query
        query_embedding = (await self.embedder.embed([query]))[0]
        
        # Search vector store
        results = await self.vector_store.search(
            query_embedding=query_embedding,
            top_k=top_k,
            filter=filter
        )
        
        return results
    
    async def get_context(
        self,
        query: str,
        top_k: int = 5,
        max_tokens: int = 4000
    ) -> str:
        """
        Get context for RAG prompt
        
        Args:
            query: User query
            top_k: Number of chunks to retrieve
            max_tokens: Approximate max tokens for context
        
        Returns:
            Formatted context string
        """
        results = await self.search(query, top_k=top_k)
        
        context_parts = []
        total_length = 0
        
        for result in results:
            # Rough token estimate (4 chars per token)
            chunk_tokens = len(result.content) // 4
            
            if total_length + chunk_tokens > max_tokens:
                break
            
            source = result.metadata.get("url", "Unknown")
            context_parts.append(f"[Source: {source}]\n{result.content}")
            total_length += chunk_tokens
        
        return "\n\n---\n\n".join(context_parts)
    
    async def delete_by_url(self, url: str) -> None:
        """Delete all chunks from a specific URL"""
        # This requires the vector store to support metadata filtering
        # Implementation depends on the specific vector store
        pass