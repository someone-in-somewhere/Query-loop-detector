#!/usr/bin/env python3
"""
Query-in-Loop Detector for Perfetto Traces
Analyzes Perfetto trace files to detect database query patterns in loops
"""

import sys
import json
import argparse
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import subprocess
import tempfile
import os


@dataclass
class QueryEvent:
    """Represents a single database query event"""
    timestamp: int  # nanoseconds
    duration: int   # nanoseconds
    thread_id: int
    process_id: int
    query_text: Optional[str]
    slice_name: str
    stack_trace: Optional[List[str]]
    thread_name: str = ""  # Name of the thread executing the query
    
    
@dataclass
class QueryLoopPattern:
    """Represents a detected query-in-loop pattern"""
    query_pattern: str
    occurrences: int
    total_duration_ms: float
    avg_duration_ms: float
    thread_id: int
    process_id: int
    first_timestamp: int
    last_timestamp: int
    stack_traces: List[List[str]]
    source_locations: List[str]
    thread_name: str = ""  # Name of the thread executing the query

    def to_dict(self):
        return asdict(self)


class PerfettoTraceParser:
    """Parse Perfetto trace files using trace_processor"""
    
    def __init__(self, trace_file: str):
        self.trace_file = trace_file
        self.trace_processor = None
        
    def _find_trace_processor(self) -> str:
        """Find trace_processor_shell executable"""
        # Try common locations
        candidates = [
            "trace_processor_shell",
            "./trace_processor_shell",
            "/usr/local/bin/trace_processor_shell",
        ]
        
        for candidate in candidates:
            try:
                subprocess.run([candidate, "--version"], 
                             capture_output=True, check=True)
                return candidate
            except (subprocess.CalledProcessError, FileNotFoundError):
                continue
                
        raise RuntimeError(
            "trace_processor_shell not found. Please download from:\n"
            "https://get.perfetto.dev/trace_processor"
        )
    
    def _execute_query(self, sql_query: str) -> List[Dict]:
        """Execute SQL query on trace using trace_processor"""
        trace_processor = self._find_trace_processor()
        
        # Create temporary SQL file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.sql', 
                                         delete=False) as f:
            f.write(sql_query)
            sql_file = f.name
        
        try:
            # Execute query and get JSON output
            cmd = [
                trace_processor,
                self.trace_file,
                "--run-metrics", sql_file,
                "--json-output"
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                # Try alternative method with direct query
                cmd = [
                    trace_processor,
                    self.trace_file,
                    "-q", sql_query
                ]
                result = subprocess.run(cmd, capture_output=True, text=True)
                
                if result.returncode != 0:
                    raise RuntimeError(f"Query failed: {result.stderr}")
                
                # Parse CSV-like output
                return self._parse_csv_output(result.stdout)
            
            return json.loads(result.stdout)
            
        finally:
            os.unlink(sql_file)
    
    def _parse_csv_output(self, output: str) -> List[Dict]:
        """Parse CSV-like output from trace_processor"""
        lines = output.strip().split('\n')
        if len(lines) < 2:
            return []
        
        headers = [h.strip() for h in lines[0].split('|')]
        results = []
        
        for line in lines[1:]:
            if line.startswith('-'):  # Skip separator lines
                continue
            values = [v.strip() for v in line.split('|')]
            if len(values) == len(headers):
                results.append(dict(zip(headers, values)))
        
        return results
    
    def get_database_queries(self) -> List[QueryEvent]:
        """Extract all database query events from trace"""

        # SQL query to get execute-related slices
        sql = """
        SELECT
            s.ts,
            s.dur / 1000.0 AS dur_us,
            s.name,
            t.name AS thread_name,
            t.utid AS thread_id,
            COALESCE(p.upid, 0) AS process_id
        FROM slice s
        JOIN thread_track tt ON s.track_id = tt.id
        JOIN thread t ON tt.utid = t.utid
        LEFT JOIN process p ON t.upid = p.upid
        WHERE s.name LIKE '%execute%'
        ORDER BY s.ts
        LIMIT 200;
        """

        results = self._execute_query(sql)

        query_events = []
        for row in results:
            # dur_us is in microseconds, convert to nanoseconds for consistency
            duration_ns = int(float(row.get('dur_us', 0)) * 1000)

            event = QueryEvent(
                timestamp=int(row.get('ts', 0)),
                duration=duration_ns,
                thread_id=int(row.get('thread_id', 0)),
                process_id=int(row.get('process_id', 0)),
                query_text=None,  # Will be extracted from args if available
                slice_name=row.get('name', ''),
                stack_trace=None,
                thread_name=row.get('thread_name', '')
            )
            query_events.append(event)

        return query_events
    
    def get_stack_trace(self, slice_id: int) -> Optional[List[str]]:
        """Get stack trace for a specific slice"""
        sql = f"""
        SELECT 
            spf.name,
            spf.source_file,
            spf.line_number
        FROM stack_profile_callsite spc
        JOIN stack_profile_frame spf ON spc.frame_id = spf.id
        WHERE spc.id IN (
            SELECT callsite_id 
            FROM heap_profile_allocation 
            WHERE ts = (SELECT ts FROM slice WHERE id = {slice_id})
        )
        ORDER BY spc.depth;
        """
        
        try:
            results = self._execute_query(sql)
            stack = []
            for row in results:
                location = f"{row.get('name', 'unknown')}"
                if row.get('source_file'):
                    location += f" ({row['source_file']}:{row.get('line_number', '?')})"
                stack.append(location)
            return stack if stack else None
        except:
            return None


class QueryLoopDetector:
    """Detect query-in-loop patterns from query events"""
    
    def __init__(self, min_repetitions: int = 3, max_time_gap_ms: float = 100):
        self.min_repetitions = min_repetitions
        self.max_time_gap_ns = max_time_gap_ms * 1_000_000  # Convert to nanoseconds
    
    def _normalize_query_name(self, slice_name: str) -> str:
        """Normalize query name for pattern matching"""
        # Remove method arguments, keep just the method name
        name = slice_name.split('(')[0]
        # Remove package paths, keep just class and method
        parts = name.split('.')
        if len(parts) > 2:
            return '.'.join(parts[-2:])
        return name
    
    def detect_patterns(self, query_events: List[QueryEvent]) -> List[QueryLoopPattern]:
        """Detect repeating query patterns that indicate loops"""
        
        if not query_events:
            return []
        
        patterns = []
        
        # Group by thread to analyze each thread separately
        by_thread = defaultdict(list)
        for event in query_events:
            by_thread[event.thread_id].append(event)
        
        for thread_id, events in by_thread.items():
            # Sort by timestamp
            events.sort(key=lambda e: e.timestamp)
            
            # Sliding window to find consecutive similar queries
            i = 0
            while i < len(events):
                current_query = self._normalize_query_name(events[i].slice_name)
                consecutive = [events[i]]
                
                j = i + 1
                while j < len(events):
                    next_query = self._normalize_query_name(events[j].slice_name)
                    time_gap = events[j].timestamp - events[j-1].timestamp
                    
                    # Check if same query pattern and within time gap
                    if next_query == current_query and time_gap < self.max_time_gap_ns:
                        consecutive.append(events[j])
                        j += 1
                    else:
                        break
                
                # If we found enough repetitions, it's likely a loop
                if len(consecutive) >= self.min_repetitions:
                    pattern = self._create_pattern(consecutive)
                    patterns.append(pattern)
                    i = j  # Skip past this pattern
                else:
                    i += 1
        
        return patterns
    
    def _create_pattern(self, events: List[QueryEvent]) -> QueryLoopPattern:
        """Create a QueryLoopPattern from consecutive events"""
        total_duration_ns = sum(e.duration for e in events)

        # Extract unique stack traces
        stack_traces = []
        source_locations = set()

        for event in events:
            if event.stack_trace:
                stack_traces.append(event.stack_trace)
                # Extract source file locations
                for frame in event.stack_trace:
                    if '(' in frame and ')' in frame:
                        location = frame[frame.find('(')+1:frame.find(')')]
                        source_locations.add(location)

        return QueryLoopPattern(
            query_pattern=self._normalize_query_name(events[0].slice_name),
            occurrences=len(events),
            total_duration_ms=total_duration_ns / 1_000_000,
            avg_duration_ms=(total_duration_ns / len(events)) / 1_000_000,
            thread_id=events[0].thread_id,
            process_id=events[0].process_id,
            first_timestamp=events[0].timestamp,
            last_timestamp=events[-1].timestamp,
            stack_traces=stack_traces[:5],  # Keep first 5 for reference
            source_locations=sorted(source_locations),
            thread_name=events[0].thread_name
        )


class ReportGenerator:
    """Generate reports from detected patterns"""
    
    @staticmethod
    def generate_console_report(patterns: List[QueryLoopPattern]):
        """Print human-readable report to console"""
        print("\n" + "="*80)
        print("QUERY-IN-LOOP DETECTION REPORT")
        print("="*80 + "\n")
        
        if not patterns:
            print("✓ No query-in-loop patterns detected!")
            return
        
        print(f"⚠️  Found {len(patterns)} potential query-in-loop pattern(s):\n")
        
        for i, pattern in enumerate(patterns, 1):
            print(f"\n{'─'*80}")
            print(f"Pattern #{i}: {pattern.query_pattern}")
            print(f"{'─'*80}")
            print(f"  Occurrences:      {pattern.occurrences} times")
            print(f"  Total Duration:   {pattern.total_duration_ms:.2f} ms")
            print(f"  Avg Duration:     {pattern.avg_duration_ms:.2f} ms")
            print(f"  Thread:           {pattern.thread_name} (ID: {pattern.thread_id})")
            print(f"  Process ID:       {pattern.process_id}")
            
            time_span_ms = (pattern.last_timestamp - pattern.first_timestamp) / 1_000_000
            print(f"  Time Span:        {time_span_ms:.2f} ms")
            
            if pattern.source_locations:
                print(f"\n  Source Locations:")
                for loc in pattern.source_locations[:3]:  # Show top 3
                    print(f"    • {loc}")
            
            if pattern.stack_traces and pattern.stack_traces[0]:
                print(f"\n  Sample Stack Trace:")
                for frame in pattern.stack_traces[0][:5]:  # Show top 5 frames
                    print(f"    {frame}")
        
        print("\n" + "="*80)
        print(f"Total performance impact: {sum(p.total_duration_ms for p in patterns):.2f} ms")
        print("="*80 + "\n")
    
    @staticmethod
    def generate_json_report(patterns: List[QueryLoopPattern], output_file: str):
        """Generate JSON report file"""
        report = {
            "summary": {
                "total_patterns": len(patterns),
                "total_performance_impact_ms": sum(p.total_duration_ms for p in patterns)
            },
            "patterns": [p.to_dict() for p in patterns]
        }
        
        with open(output_file, 'w') as f:
            json.dump(report, f, indent=2)
        
        print(f"✓ JSON report saved to: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description="Detect query-in-loop patterns from Perfetto trace files"
    )
    parser.add_argument(
        "trace_file",
        help="Path to Perfetto .trace file"
    )
    parser.add_argument(
        "--min-repetitions",
        type=int,
        default=3,
        help="Minimum number of repetitions to consider a loop (default: 3)"
    )
    parser.add_argument(
        "--max-time-gap",
        type=float,
        default=100,
        help="Maximum time gap between queries in ms (default: 100)"
    )
    parser.add_argument(
        "--json-output",
        help="Output JSON report to file"
    )
    
    args = parser.parse_args()
    
    print(f"\n🔍 Analyzing trace file: {args.trace_file}")
    print(f"   Min repetitions: {args.min_repetitions}")
    print(f"   Max time gap: {args.max_time_gap} ms\n")
    
    try:
        # Parse trace
        print("📊 Parsing Perfetto trace...")
        parser = PerfettoTraceParser(args.trace_file)
        query_events = parser.get_database_queries()
        print(f"   Found {len(query_events)} database query events")
        
        # Detect patterns
        print("\n🔎 Detecting query-in-loop patterns...")
        detector = QueryLoopDetector(
            min_repetitions=args.min_repetitions,
            max_time_gap_ms=args.max_time_gap
        )
        patterns = detector.detect_patterns(query_events)
        
        # Generate reports
        ReportGenerator.generate_console_report(patterns)
        
        if args.json_output:
            ReportGenerator.generate_json_report(patterns, args.json_output)
        
        # Exit code indicates if issues were found
        sys.exit(1 if patterns else 0)
        
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
