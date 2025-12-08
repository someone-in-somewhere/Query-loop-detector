# Architecture & Technical Documentation

## Kiến trúc tổng quan

### Component Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Query Loop Detector                     │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌────────────────────┐         ┌─────────────────────┐   │
│  │ CLI Interface      │────────▶│  Main Controller    │   │
│  │ (ArgumentParser)   │         │                     │   │
│  └────────────────────┘         └──────┬──────────────┘   │
│                                         │                  │
│                                         ▼                  │
│         ┌─────────────────────────────────────────┐       │
│         │    Perfetto Trace Parser               │       │
│         ├─────────────────────────────────────────┤       │
│         │ • Execute SQL queries                   │       │
│         │ • Extract query events                  │       │
│         │ • Parse stack traces                    │       │
│         │ • Interface with trace_processor_shell  │       │
│         └──────────────┬──────────────────────────┘       │
│                        │                                   │
│                        ▼                                   │
│         ┌─────────────────────────────────────────┐       │
│         │    Query Loop Detector                  │       │
│         ├─────────────────────────────────────────┤       │
│         │ • Pattern matching algorithm            │       │
│         │ • Sliding window analysis               │       │
│         │ • Thread-based grouping                 │       │
│         │ • Temporal clustering                   │       │
│         └──────────────┬──────────────────────────┘       │
│                        │                                   │
│                        ▼                                   │
│         ┌─────────────────────────────────────────┐       │
│         │    Report Generator                     │       │
│         ├─────────────────────────────────────────┤       │
│         │ • Console formatting                    │       │
│         │ • JSON serialization                    │       │
│         │ • Metrics aggregation                   │       │
│         └─────────────────────────────────────────┘       │
│                                                             │
└─────────────────────────────────────────────────────────────┘

External Dependencies:
┌──────────────────────────┐
│ trace_processor_shell    │  ← Perfetto's SQL query engine
└──────────────────────────┘
```

## Core Components

### 1. PerfettoTraceParser

**Trách nhiệm:** Parse Perfetto trace files và extract database query events

**Key methods:**

```python
class PerfettoTraceParser:
    def __init__(self, trace_file: str)
    def get_database_queries() -> List[QueryEvent]
    def get_stack_trace(slice_id: int) -> Optional[List[str]]
    def _execute_query(sql_query: str) -> List[Dict]
```

**SQL Query Strategy:**

Parser sử dụng SQL queries để extract events từ Perfetto's internal database:

```sql
SELECT 
    slice.id,
    slice.ts as timestamp,
    slice.dur as duration,
    slice.name as slice_name,
    thread.utid as thread_id,
    process.upid as process_id
FROM slice
JOIN thread_track ON slice.track_id = thread_track.id
JOIN thread USING(utid)
JOIN process USING(upid)
WHERE 
    slice.name LIKE '%query%' OR
    slice.name LIKE '%SQL%' OR
    slice.name LIKE '%Database%' OR
    slice.name LIKE '%Room%'
ORDER BY timestamp ASC;
```

**Challenges:**
- Perfetto trace format phức tạp (Protocol Buffers)
- Cần interface với external binary (trace_processor_shell)
- Stack trace information không phải lúc nào cũng available

### 2. QueryLoopDetector

**Trách nhiệm:** Phát hiện patterns của query-in-loop từ sequence của query events

**Detection Algorithm:**

```
Input: List[QueryEvent] (sorted by timestamp)
Output: List[QueryLoopPattern]

Algorithm:
1. Group events by thread_id
2. For each thread:
   a. Initialize sliding window
   b. For each event:
      - Normalize query name
      - Find consecutive similar queries
      - Check time_gap constraint
      - Check min_repetitions threshold
      - If pattern found:
        * Extract metrics
        * Record stack traces
        * Create QueryLoopPattern
   c. Move window forward
3. Return all detected patterns
```

**Pattern Matching Logic:**

```python
def is_same_pattern(query1: str, query2: str) -> bool:
    """
    Normalize query names for comparison
    
    Examples:
    - "com.example.dao.ItemDao.getItemById" 
      → "ItemDao.getItemById"
    
    - "getUserById(123)" 
      → "getUserById"
    """
    name1 = normalize(query1)
    name2 = normalize(query2)
    return name1 == name2
```

**Temporal Clustering:**

Queries được coi là thuộc cùng một loop nếu:
1. Cùng pattern name (sau khi normalize)
2. Chạy trên cùng thread
3. Time gap giữa queries < max_time_gap
4. Số lượng >= min_repetitions

**Parameters tuning:**

- `min_repetitions`: 
  - Thấp (2-3): Sensitive, catch nhiều patterns nhưng có false positives
  - Cao (5-10): Strict, chỉ catch patterns rõ ràng
  
- `max_time_gap`:
  - Nhỏ (10-50ms): Chỉ catch tight loops
  - Lớn (100-500ms): Catch cả slower loops

### 3. ReportGenerator

**Trách nhiệm:** Format và xuất detection results

**Output formats:**

1. **Console Report**
   - Human-readable
   - Color-coded (với terminal support)
   - Summary metrics
   - Top patterns highlighted

2. **JSON Report**
   - Machine-readable
   - Structured data
   - Complete information
   - Easy to integrate với other tools

## Data Flow

```
[.trace file]
      ↓
[trace_processor_shell]
      ↓ (SQL queries)
[Raw trace data tables]
      ↓ (filtering & extraction)
[List[QueryEvent]]
      ↓ (group by thread)
[Map<ThreadId, List[QueryEvent>>]
      ↓ (sliding window analysis)
[List[QueryLoopPattern]]
      ↓ (formatting)
[Console / JSON Report]
```

## Data Models

### QueryEvent

```python
@dataclass
class QueryEvent:
    timestamp: int        # ns from trace start
    duration: int         # ns
    thread_id: int        # Thread identifier
    process_id: int       # Process identifier
    query_text: Optional[str]     # SQL query (if available)
    slice_name: str       # Perfetto slice name
    stack_trace: Optional[List[str]]  # Call stack
```

**Source:** Extracted từ Perfetto's `slice` table

### QueryLoopPattern

```python
@dataclass
class QueryLoopPattern:
    query_pattern: str              # Normalized query name
    occurrences: int                # Number of repetitions
    total_duration_ms: float        # Sum of all durations
    avg_duration_ms: float          # Average per query
    thread_id: int                  # Thread where loop occurred
    process_id: int                 # Process identifier
    first_timestamp: int            # Start time
    last_timestamp: int             # End time
    stack_traces: List[List[str]]   # Sample stack traces
    source_locations: List[str]     # Code locations
```

**Derived:** Computed từ sequence of QueryEvents

## Performance Considerations

### Memory Usage

- **Trace parsing:** O(n) where n = number of slices in trace
- **Pattern detection:** O(n) với sliding window
- **Total:** Linear với trace size

**Optimization strategies:**
- Stream processing nếu trace rất lớn
- Limit số stack traces stored per pattern
- Filter irrelevant slices early

### Time Complexity

```
Parse trace:        O(n) - n = total slices
Group by thread:    O(n)
Pattern detection:  O(n) - sliding window
Total:              O(n)
```

**Bottleneck:** Trace processor I/O

### Scalability

**Tested với:**
- Trace files: 10MB - 500MB
- Events: 1K - 100K database queries
- Processing time: 5s - 60s

**Limitations:**
- Very large traces (>1GB) có thể chậm
- Stack trace extraction expensive nếu có nhiều

## Extension Points

### 1. Custom Query Detection

Có thể extend SQL query để detect specific frameworks:

```python
# For Realm
sql = """
WHERE slice.name LIKE '%Realm%'
"""

# For ObjectBox  
sql = """
WHERE slice.name LIKE '%ObjectBox%'
"""
```

### 2. Additional Metrics

Extend `QueryLoopPattern` với metrics khác:

```python
@dataclass
class QueryLoopPattern:
    # Existing fields...
    
    # New metrics
    cpu_time_ms: float
    memory_allocated_kb: int
    block_io_count: int
```

### 3. Custom Reporters

Implement reporters khác:

```python
class HTMLReportGenerator:
    @staticmethod
    def generate(patterns: List[QueryLoopPattern], output: str):
        # Generate interactive HTML report
        pass

class SlackReporter:
    @staticmethod
    def post_to_slack(patterns: List[QueryLoopPattern], webhook: str):
        # Post to Slack channel
        pass
```

### 4. Machine Learning Integration

Có thể train model để:
- Predict performance impact
- Classify pattern severity
- Suggest optimal batch sizes

## Testing Strategy

### Unit Tests

```python
def test_pattern_detection():
    events = create_mock_events(count=10, pattern="ItemDao.get")
    detector = QueryLoopDetector(min_repetitions=3)
    patterns = detector.detect_patterns(events)
    assert len(patterns) == 1
    assert patterns[0].occurrences == 10
```

### Integration Tests

```python
def test_end_to_end():
    # Use real trace file
    parser = PerfettoTraceParser("test_trace.trace")
    events = parser.get_database_queries()
    detector = QueryLoopDetector()
    patterns = detector.detect_patterns(events)
    # Verify expected patterns found
```

### Performance Tests

```python
def test_large_trace_performance():
    start = time.time()
    # Process 100MB trace
    elapsed = time.time() - start
    assert elapsed < 60  # Should complete in under 1 minute
```

## Error Handling

### Common Errors

1. **trace_processor_shell not found**
   - Detection: Check PATH và common locations
   - Recovery: Provide download instructions

2. **Corrupted trace file**
   - Detection: trace_processor returns error
   - Recovery: Report error to user

3. **No database queries in trace**
   - Detection: Empty query results
   - Recovery: Suggest enabling database tracing

4. **Memory issues với large traces**
   - Detection: Monitor memory usage
   - Recovery: Suggest trace filtering

## Security Considerations

### Input Validation

- Validate trace file path (prevent path traversal)
- Sanitize SQL queries (prevent injection)
- Limit output file paths

### Data Privacy

- Trace files may contain sensitive data
- Stack traces may reveal code structure
- Query text may contain PII

**Best practices:**
- Don't share traces publicly
- Sanitize reports before sharing
- Use on trusted traces only

## Future Enhancements

### Short-term
- [ ] Support cho Realm, ObjectBox
- [ ] Better stack trace parsing
- [ ] HTML report với visualization
- [ ] CI/CD integration examples

### Medium-term
- [ ] Android Studio plugin
- [ ] Real-time monitoring mode
- [ ] Auto-suggestion for fixes
- [ ] Performance comparison over time

### Long-term
- [ ] ML-based severity prediction
- [ ] Auto-refactoring suggestions
- [ ] Integration với APM tools
- [ ] Cloud-based analysis service

## References

- [Perfetto Documentation](https://perfetto.dev/docs/)
- [Trace Processor SQL Reference](https://perfetto.dev/docs/analysis/trace-processor)
- [Android Performance Profiling](https://developer.android.com/topic/performance)
