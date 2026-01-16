"""
Document Search Tool for InteractivAI Documentation

Provides semantic search over PDF documentation with proper citations.
Returns relevant sections with document name, page numbers, and context.
"""

import os
import re
import sys
import json
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from contextlib import contextmanager

logger = logging.getLogger("doc-search")


@contextmanager
def suppress_stdout_stderr():
    """
    Context manager to suppress stdout/stderr output.
    Critical for MCP servers where stdout is used for JSON-RPC communication.
    MuPDF prints warnings to stdout which corrupts the protocol.
    """
    # Save original file descriptors
    stdout_fd = sys.stdout.fileno()
    stderr_fd = sys.stderr.fileno()

    # Save copies of the original fds
    saved_stdout_fd = os.dup(stdout_fd)
    saved_stderr_fd = os.dup(stderr_fd)

    try:
        # Redirect stdout/stderr to /dev/null
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, stdout_fd)
        os.dup2(devnull, stderr_fd)
        os.close(devnull)
        yield
    finally:
        # Restore original stdout/stderr
        os.dup2(saved_stdout_fd, stdout_fd)
        os.dup2(saved_stderr_fd, stderr_fd)
        os.close(saved_stdout_fd)
        os.close(saved_stderr_fd)


# Try to import PDF libraries
try:
    import fitz  # PyMuPDF
    PDF_LIBRARY = "pymupdf"
except ImportError:
    try:
        import pdfplumber
        PDF_LIBRARY = "pdfplumber"
    except ImportError:
        PDF_LIBRARY = None
        logger.warning("No PDF library available. Install pymupdf or pdfplumber.")


@dataclass
class DocumentChunk:
    """A chunk of text from a document with citation info"""
    document_name: str
    document_path: str
    page_number: int
    section_title: Optional[str]
    content: str
    chunk_id: str
    
    def to_citation(self) -> str:
        """Format as a citation string"""
        if self.section_title:
            return f'"{self.document_name}", Page {self.page_number}, Section: {self.section_title}'
        return f'"{self.document_name}", Page {self.page_number}'


@dataclass
class SearchResult:
    """A search result with relevance score and citation"""
    chunk: DocumentChunk
    relevance_score: float
    matched_terms: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "content": self.chunk.content,
            "citation": self.chunk.to_citation(),
            "document": self.chunk.document_name,
            "page": self.chunk.page_number,
            "section": self.chunk.section_title,
            "relevance_score": self.relevance_score,
            "matched_terms": self.matched_terms
        }


class DocumentIndex:
    """Index for searching documentation"""
    
    def __init__(self, docs_path: str):
        self.docs_path = Path(docs_path)
        self.chunks: List[DocumentChunk] = []
        self.documents: Dict[str, Dict[str, Any]] = {}
        self._indexed = False
        
    def index_documents(self) -> Dict[str, Any]:
        """Index all PDF documents in the docs directory"""
        if PDF_LIBRARY is None:
            return {"error": "No PDF library available. Install: pip install pymupdf"}
        
        self.chunks = []
        self.documents = {}
        
        pdf_files = list(self.docs_path.glob("**/*.pdf"))
        logger.info(f"Found {len(pdf_files)} PDF files to index")
        
        for pdf_path in pdf_files:
            try:
                doc_chunks = self._index_pdf(pdf_path)
                self.chunks.extend(doc_chunks)
                self.documents[pdf_path.name] = {
                    "path": str(pdf_path),
                    "name": pdf_path.name,
                    "chunks": len(doc_chunks),
                    "pages": max(c.page_number for c in doc_chunks) if doc_chunks else 0
                }
                logger.info(f"Indexed {pdf_path.name}: {len(doc_chunks)} chunks")
            except Exception as e:
                logger.error(f"Error indexing {pdf_path}: {e}")
                
        self._indexed = True
        return {
            "documents_indexed": len(self.documents),
            "total_chunks": len(self.chunks),
            "documents": list(self.documents.keys())
        }
    
    def _index_pdf(self, pdf_path: Path) -> List[DocumentChunk]:
        """Extract and chunk text from a PDF"""
        chunks = []
        doc_name = pdf_path.name
        
        if PDF_LIBRARY == "pymupdf":
            chunks = self._index_pdf_pymupdf(pdf_path, doc_name)
        elif PDF_LIBRARY == "pdfplumber":
            chunks = self._index_pdf_pdfplumber(pdf_path, doc_name)
            
        return chunks
    
    def _index_pdf_pymupdf(self, pdf_path: Path, doc_name: str) -> List[DocumentChunk]:
        """Index PDF using PyMuPDF"""
        chunks = []

        # Suppress MuPDF stdout/stderr to prevent corrupting MCP JSON-RPC communication
        with suppress_stdout_stderr():
            doc = fitz.open(str(pdf_path))

            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()

                if not text.strip():
                    continue

                # Split into paragraphs/sections
                paragraphs = self._split_into_chunks(text, page_num + 1, doc_name, str(pdf_path))
                chunks.extend(paragraphs)

            doc.close()

        return chunks
    
    def _index_pdf_pdfplumber(self, pdf_path: Path, doc_name: str) -> List[DocumentChunk]:
        """Index PDF using pdfplumber"""
        import pdfplumber
        chunks = []
        
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page_num, page in enumerate(pdf.pages):
                text = page.extract_text()
                
                if not text or not text.strip():
                    continue
                    
                paragraphs = self._split_into_chunks(text, page_num + 1, doc_name, str(pdf_path))
                chunks.extend(paragraphs)
                
        return chunks
    
    def _split_into_chunks(self, text: str, page_num: int, doc_name: str, doc_path: str) -> List[DocumentChunk]:
        """Split text into searchable chunks with section detection"""
        chunks = []
        
        # Clean the text
        text = re.sub(r'\s+', ' ', text).strip()
        
        # Try to detect section headers (lines that look like titles)
        # Common patterns: numbered sections, ALL CAPS, or short lines followed by content
        lines = text.split('. ')
        
        current_section = None
        current_content = []
        chunk_size = 500  # characters per chunk
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
                
            # Detect section headers (heuristic)
            if self._looks_like_header(line):
                # Save previous chunk
                if current_content:
                    content = '. '.join(current_content)
                    if len(content) > 50:  # Only save substantial chunks
                        chunks.append(DocumentChunk(
                            document_name=doc_name,
                            document_path=doc_path,
                            page_number=page_num,
                            section_title=current_section,
                            content=content,
                            chunk_id=f"{doc_name}:p{page_num}:c{len(chunks)}"
                        ))
                current_section = line
                current_content = []
            else:
                current_content.append(line)
                
                # If chunk is getting too large, split it
                combined = '. '.join(current_content)
                if len(combined) > chunk_size:
                    chunks.append(DocumentChunk(
                        document_name=doc_name,
                        document_path=doc_path,
                        page_number=page_num,
                        section_title=current_section,
                        content=combined,
                        chunk_id=f"{doc_name}:p{page_num}:c{len(chunks)}"
                    ))
                    current_content = []
        
        # Don't forget the last chunk
        if current_content:
            content = '. '.join(current_content)
            if len(content) > 50:
                chunks.append(DocumentChunk(
                    document_name=doc_name,
                    document_path=doc_path,
                    page_number=page_num,
                    section_title=current_section,
                    content=content,
                    chunk_id=f"{doc_name}:p{page_num}:c{len(chunks)}"
                ))
                
        return chunks
    
    def _looks_like_header(self, line: str) -> bool:
        """Heuristic to detect section headers"""
        line = line.strip()
        
        # Too long to be a header
        if len(line) > 100:
            return False
            
        # Numbered section (e.g., "1.2 Data Preparation")
        if re.match(r'^\d+(\.\d+)*\s+\w', line):
            return True
            
        # All caps (e.g., "DATA PREPARATION")
        if line.isupper() and len(line) > 3:
            return True
            
        # Title case with specific keywords
        title_keywords = ['introduction', 'overview', 'summary', 'chapter', 'section', 
                         'best practice', 'recommendation', 'workflow', 'step', 'guide']
        if any(kw in line.lower() for kw in title_keywords) and len(line) < 60:
            return True
            
        return False
    
    def search(self, query: str, top_k: int = 5, doc_filter: Optional[str] = None) -> List[SearchResult]:
        """Search the indexed documents"""
        if not self._indexed:
            self.index_documents()
            
        if not self.chunks:
            return []
        
        # Tokenize query
        query_terms = self._tokenize(query.lower())
        
        results = []
        for chunk in self.chunks:
            # Apply document filter if specified
            if doc_filter and doc_filter.lower() not in chunk.document_name.lower():
                continue
                
            # Calculate relevance score
            score, matched = self._calculate_relevance(query_terms, chunk)
            
            if score > 0:
                results.append(SearchResult(
                    chunk=chunk,
                    relevance_score=score,
                    matched_terms=matched
                ))
        
        # Sort by relevance and return top_k
        results.sort(key=lambda x: x.relevance_score, reverse=True)
        return results[:top_k]
    
    def _tokenize(self, text: str) -> List[str]:
        """Simple tokenization"""
        # Remove punctuation and split
        text = re.sub(r'[^\w\s]', ' ', text)
        return [t for t in text.lower().split() if len(t) > 2]
    
    def _calculate_relevance(self, query_terms: List[str], chunk: DocumentChunk) -> Tuple[float, List[str]]:
        """Calculate relevance score using TF-IDF-like scoring"""
        content_lower = chunk.content.lower()
        section_lower = (chunk.section_title or "").lower()
        
        score = 0.0
        matched_terms = []
        
        for term in query_terms:
            # Check content
            term_count = content_lower.count(term)
            if term_count > 0:
                # TF component (log-scaled)
                tf = 1 + (term_count * 0.5)
                score += tf
                matched_terms.append(term)
                
            # Bonus for section title match
            if term in section_lower:
                score += 2.0
                
        # Normalize by query length
        if query_terms:
            score = score / len(query_terms)
            
        # Bonus for matching multiple terms
        if len(matched_terms) > 1:
            score *= (1 + len(matched_terms) * 0.2)
            
        return score, matched_terms
    
    def get_document_list(self) -> List[Dict[str, Any]]:
        """Get list of indexed documents"""
        if not self._indexed:
            self.index_documents()
        return list(self.documents.values())


# Global index instance
_doc_index: Optional[DocumentIndex] = None


def get_doc_index(docs_path: str = None) -> DocumentIndex:
    """Get or create the document index"""
    global _doc_index
    
    if _doc_index is None:
        if docs_path is None:
            # Default path
            docs_path = os.path.join(os.path.dirname(__file__), "docs", "interactivai")
        _doc_index = DocumentIndex(docs_path)
        
    return _doc_index


def search_documentation(
    query: str, 
    top_k: int = 5, 
    doc_filter: Optional[str] = None,
    include_content: bool = True
) -> Dict[str, Any]:
    """
    Search InteractivAI documentation
    
    Args:
        query: Search query (natural language)
        top_k: Number of results to return
        doc_filter: Optional filter by document name (e.g., "best-practices")
        include_content: Whether to include full content in results
        
    Returns:
        Dict with search results and citations
    """
    index = get_doc_index()
    results = index.search(query, top_k=top_k, doc_filter=doc_filter)
    
    if not results:
        return {
            "query": query,
            "results": [],
            "message": "No relevant documentation found for your query."
        }
    
    formatted_results = []
    for r in results:
        result_dict = {
            "citation": r.chunk.to_citation(),
            "document": r.chunk.document_name,
            "page": r.chunk.page_number,
            "section": r.chunk.section_title,
            "relevance": round(r.relevance_score, 2),
            "matched_terms": r.matched_terms
        }
        if include_content:
            result_dict["content"] = r.chunk.content
        formatted_results.append(result_dict)
    
    return {
        "query": query,
        "results_count": len(formatted_results),
        "results": formatted_results,
        "sources": list(set(r.chunk.document_name for r in results))
    }


def list_available_documents() -> Dict[str, Any]:
    """List all available documentation"""
    index = get_doc_index()
    docs = index.get_document_list()
    
    return {
        "documents": docs,
        "total_documents": len(docs),
        "index_status": "indexed" if index._indexed else "not_indexed"
    }


# For testing
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # Test indexing and search
    docs_path = os.path.join(os.path.dirname(__file__), "docs", "interactivai")
    index = DocumentIndex(docs_path)
    
    print("Indexing documents...")
    result = index.index_documents()
    print(f"Indexed: {result}")
    
    print("\nSearching for 'best practices for seismic interpretation'...")
    results = search_documentation("best practices for seismic interpretation")
    print(json.dumps(results, indent=2))
