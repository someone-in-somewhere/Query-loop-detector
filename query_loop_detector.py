#!/usr/bin/env python3
"""
Query-in-Loop Detector for Perfetto Traces
Analyzes Perfetto trace files to detect database query patterns in loops

No external dependencies required - uses only Python standard library.
Reads .trace files directly using sqlite3.
"""

import sys
import json
import argparse
import sqlite3
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional
from collections import defaultdict


@dataclass
class QueryEvent:
    """Represents a single database query event from Perfetto trace"""
    id: int                    # slice id
    timestamp: int             # ts - nanoseconds
    duration: int              # dur - nanoseconds
    track_id: int              # track_id
    name: str                  # slice name
    category: Optional[str]    # category
    depth: int                 # depth in call stack
    stack_id: Optional[int]    # stack_id
    parent_stack_id: Optional[int]  # parent_stack_id
    parent_id: Optional[int]   # parent_id
    arg_set_id: Optional[int]  # arg_set_id
    thread_dur: Optional[int]  # thread_dur
    cat: Optional[str]         # cat


@dataclass
class QueryLoopPattern:
    """Represents a detected query-in-loop pattern"""
    query_pattern: str
    occurrences: int
    total_duration_ms: float
    avg_duration_ms: float
    track_id: int              # track_id to identify the execution context
    first_timestamp: int
    last_timestamp: int
    events: List[QueryEvent]   # List of all events in this pattern

    def to_dict(self):
        result = asdict(self)
        # Convert events to simpler format for JSON
        result['events'] = [asdict(e) for e in self.events]
        return result


class PerfettoTraceParser:
    """Parse Perfetto trace files directly using sqlite3 (no external tools needed)"""

    def __init__(self, trace_file: str):
        self.trace_file = trace_file
        self.connection = None

    def _connect(self) -> sqlite3.Connection:
        """Connect to the trace file as SQLite database"""
        if self.connection is None:
            try:
                self.connection = sqlite3.connect(self.trace_file)
                self.connection.row_factory = sqlite3.Row
            except sqlite3.Error as e:
                raise RuntimeError(
                    f"Cannot open trace file as SQLite database: {e}\n"
                    f"Make sure the file is a valid Perfetto trace in SQLite format."
                )
        return self.connection

    def _execute_query(self, sql_query: str) -> List[Dict]:
        """Execute SQL query on trace file"""
        conn = self._connect()
        try:
            cursor = conn.execute(sql_query)
            columns = [description[0] for description in cursor.description]
            results = []
            for row in cursor.fetchall():
                results.append(dict(zip(columns, row)))
            return results
        except sqlite3.Error as e:
            raise RuntimeError(f"SQL query failed: {e}")

    def get_database_queries(self) -> List[QueryEvent]:
        """Extract all database query events from trace"""

        # SQL query to get all events with name starting with [P]
        sql = """
        SELECT * FROM slice
        WHERE name LIKE '[P]%'
        ORDER BY ts;
        """

        results = self._execute_query(sql)

        query_events = []
        for row in results:
            event = QueryEvent(
                id=int(row.get('id', 0)),
                timestamp=int(row.get('ts', 0)),
                duration=int(row.get('dur', 0)),
                track_id=int(row.get('track_id', 0)),
                name=row.get('name', ''),
                category=row.get('category'),
                depth=int(row.get('depth', 0)),
                stack_id=int(row.get('stack_id')) if row.get('stack_id') else None,
                parent_stack_id=int(row.get('parent_stack_id')) if row.get('parent_stack_id') else None,
                parent_id=int(row.get('parent_id')) if row.get('parent_id') else None,
                arg_set_id=int(row.get('arg_set_id')) if row.get('arg_set_id') else None,
                thread_dur=int(row.get('thread_dur')) if row.get('thread_dur') else None,
                cat=row.get('cat')
            )
            query_events.append(event)

        return query_events

    def get_table_info(self) -> List[str]:
        """Get list of available tables in the trace file"""
        sql = "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
        results = self._execute_query(sql)
        return [row['name'] for row in results]

    def close(self):
        """Close the database connection"""
        if self.connection:
            self.connection.close()
            self.connection = None


class QueryLoopDetector:
    """Detect query-in-loop patterns from query events"""

    def __init__(self, min_repetitions: int = 3, max_time_gap_ms: float = 100):
        self.min_repetitions = min_repetitions
        self.max_time_gap_ns = max_time_gap_ms * 1_000_000  # Convert to nanoseconds

    def _normalize_query_name(self, name: str) -> str:
        """Normalize query name for pattern matching"""
        # Remove method arguments, keep just the method name
        normalized = name.split('(')[0]
        # Remove package paths, keep just class and method
        parts = normalized.split('.')
        if len(parts) > 2:
            return '.'.join(parts[-2:])
        return normalized

    def detect_patterns(self, query_events: List[QueryEvent]) -> List[QueryLoopPattern]:
        """Detect repeating query patterns that indicate loops"""

        if not query_events:
            return []

        patterns = []

        # Group by track_id to analyze each execution context separately
        by_track = defaultdict(list)
        for event in query_events:
            by_track[event.track_id].append(event)

        for track_id, events in by_track.items():
            # Sort by timestamp
            events.sort(key=lambda e: e.timestamp)

            # Sliding window to find consecutive similar queries
            i = 0
            while i < len(events):
                current_query = self._normalize_query_name(events[i].name)
                consecutive = [events[i]]

                j = i + 1
                while j < len(events):
                    next_query = self._normalize_query_name(events[j].name)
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

        return QueryLoopPattern(
            query_pattern=self._normalize_query_name(events[0].name),
            occurrences=len(events),
            total_duration_ms=total_duration_ns / 1_000_000,
            avg_duration_ms=(total_duration_ns / len(events)) / 1_000_000,
            track_id=events[0].track_id,
            first_timestamp=events[0].timestamp,
            last_timestamp=events[-1].timestamp,
            events=events  # Store all events for detailed analysis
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
            print("No query-in-loop patterns detected!")
            return

        print(f"Found {len(patterns)} potential query-in-loop pattern(s):\n")

        for i, pattern in enumerate(patterns, 1):
            print(f"\n{'-'*80}")
            print(f"Pattern #{i}: {pattern.query_pattern}")
            print(f"{'-'*80}")
            print(f"  Occurrences:      {pattern.occurrences} times")
            print(f"  Total Duration:   {pattern.total_duration_ms:.2f} ms")
            print(f"  Avg Duration:     {pattern.avg_duration_ms:.2f} ms")
            print(f"  Track ID:         {pattern.track_id}")

            time_span_ms = (pattern.last_timestamp - pattern.first_timestamp) / 1_000_000
            print(f"  Time Span:        {time_span_ms:.2f} ms")

            # Show first few events as samples
            if pattern.events:
                print(f"\n  Sample Events (first 5):")
                for j, event in enumerate(pattern.events[:5], 1):
                    dur_ms = event.duration / 1_000_000
                    print(f"    {j}. {event.name}")
                    print(f"       Duration: {dur_ms:.3f} ms | Depth: {event.depth}")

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

        print(f"JSON report saved to: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description="Detect query-in-loop patterns from Perfetto trace files (SQLite format)"
    )
    parser.add_argument(
        "trace_file",
        help="Path to Perfetto .trace file (SQLite format)"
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
    parser.add_argument(
        "--list-tables",
        action="store_true",
        help="List available tables in the trace file and exit"
    )

    args = parser.parse_args()

    print(f"\nAnalyzing trace file: {args.trace_file}")

    trace_parser = None
    try:
        # Parse trace
        print("Parsing Perfetto trace (SQLite format)...")
        trace_parser = PerfettoTraceParser(args.trace_file)

        # If user wants to list tables
        if args.list_tables:
            tables = trace_parser.get_table_info()
            print(f"\nAvailable tables in trace file:")
            for table in tables:
                print(f"  - {table}")
            sys.exit(0)

        print(f"Min repetitions: {args.min_repetitions}")
        print(f"Max time gap: {args.max_time_gap} ms\n")

        query_events = trace_parser.get_database_queries()
        print(f"Found {len(query_events)} query events matching pattern '[P]%'")

        # Detect patterns
        print("\nDetecting query-in-loop patterns...")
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
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(2)

    finally:
        if trace_parser:
            trace_parser.close()


if __name__ == "__main__":
    main()
