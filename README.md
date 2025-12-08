# Query-in-Loop Detector for Android Perfetto Traces

Tool phát hiện các pattern query-in-loop từ Perfetto trace files, giúp identify performance bottlenecks trong Android apps.

## 🎯 Tính năng

- ✅ Parse Perfetto `.trace` files
- ✅ Phát hiện các query chạy liên tiếp (dấu hiệu của loop)
- ✅ Extract stack traces để tìm source code location
- ✅ Tính toán performance impact (duration, occurrences)
- ✅ Generate reports (console và JSON)
- ✅ Configurable detection parameters

## 📋 Yêu cầu

### 1. Python
- Python 3.7 trở lên
- Không cần external dependencies (chỉ dùng standard library)

### 2. Perfetto Trace Processor
Download `trace_processor_shell`:

```bash
# Linux/macOS
curl -LO https://get.perfetto.dev/trace_processor
chmod +x trace_processor_shell

# Hoặc tải từ: https://github.com/google/perfetto/releases
```

Đặt `trace_processor_shell` vào:
- Cùng thư mục với tool
- `/usr/local/bin/`
- Hoặc thêm vào PATH

## 🚀 Cài đặt

```bash
# Clone hoặc download tool
git clone <repo-url>
cd query-loop-detector

# Cấp quyền execute
chmod +x query_loop_detector.py

# Download trace_processor
curl -LO https://get.perfetto.dev/trace_processor
chmod +x trace_processor_shell
```

## 📖 Cách sử dụng

### Basic Usage

```bash
python query_loop_detector.py your_trace.trace
```

### Advanced Options

```bash
# Thay đổi threshold cho detection
python query_loop_detector.py trace.trace --min-repetitions 5 --max-time-gap 50

# Export JSON report
python query_loop_detector.py trace.trace --json-output report.json

# Full example
python query_loop_detector.py trace.trace \
    --min-repetitions 3 \
    --max-time-gap 100 \
    --json-output detailed_report.json
```

### Parameters

- `trace_file`: Path đến Perfetto `.trace` file (required)
- `--min-repetitions`: Số lần query lặp lại tối thiểu để coi là loop (default: 3)
- `--max-time-gap`: Khoảng thời gian tối đa giữa các queries (ms) (default: 100)
- `--json-output`: Path để save JSON report

## 📊 Thu thập Perfetto Traces

### Cách 1: Android Studio
1. Mở Android Studio Profiler
2. Chọn app của bạn
3. Click vào CPU profiler → Record
4. Thực hiện thao tác có performance issue
5. Stop recording → Save trace as `.trace` file

### Cách 2: Command Line

```bash
# Start recording
adb shell perfetto \
  -c - --txt \
  -o /data/misc/perfetto-traces/trace.perfetto-trace <<EOF
buffers: {
    size_kb: 63488
    fill_policy: RING_BUFFER
}
data_sources: {
    config {
        name: "linux.ftrace"
        ftrace_config {
            ftrace_events: "sched/sched_switch"
            ftrace_events: "power/suspend_resume"
            ftrace_events: "sched/sched_wakeup"
            atrace_categories: "dalvik"
            atrace_categories: "database"
            atrace_apps: "com.your.package.name"
        }
    }
}
duration_ms: 10000
EOF

# Pull trace file
adb pull /data/misc/perfetto-traces/trace.perfetto-trace ./my_trace.trace
```

### Cách 3: Programmatically trong app

Thêm custom trace points vào code:

```kotlin
import android.os.Trace

// Trong ViewModel hoặc Repository
fun loadItems(ids: List<Int>) {
    Trace.beginSection("loadItems")
    try {
        for (id in ids) {
            Trace.beginSection("loadItemById-$id")  // Mark each query
            val item = database.getItemById(id)
            Trace.endSection()
        }
    } finally {
        Trace.endSection()
    }
}
```

## 📈 Output Format

### Console Report

```
================================================================================
QUERY-IN-LOOP DETECTION REPORT
================================================================================

⚠️  Found 2 potential query-in-loop pattern(s):

────────────────────────────────────────────────────────────────────────────────
Pattern #1: ItemDao.getItemById
────────────────────────────────────────────────────────────────────────────────
  Occurrences:      15 times
  Total Duration:   450.23 ms
  Avg Duration:     30.02 ms
  Thread ID:        12345
  Process ID:       5678
  Time Span:        500.45 ms

  Source Locations:
    • MainActivity.kt:125
    • ItemRepository.kt:67

  Sample Stack Trace:
    ItemDao.getItemById (ItemDao.kt:42)
    ItemRepository.loadItems (ItemRepository.kt:67)
    MainViewModel.fetchData (MainViewModel.kt:89)
    ...
```

### JSON Report

```json
{
  "summary": {
    "total_patterns": 2,
    "total_performance_impact_ms": 850.45
  },
  "patterns": [
    {
      "query_pattern": "ItemDao.getItemById",
      "occurrences": 15,
      "total_duration_ms": 450.23,
      "avg_duration_ms": 30.02,
      "thread_id": 12345,
      "process_id": 5678,
      "first_timestamp": 1234567890000,
      "last_timestamp": 1234567890500,
      "source_locations": [
        "MainActivity.kt:125",
        "ItemRepository.kt:67"
      ],
      "stack_traces": [...]
    }
  ]
}
```

## 🔧 Cách hoạt động

### 1. Parse Trace File
Tool sử dụng Perfetto Trace Processor để parse `.trace` file và extract các database-related events qua SQL queries.

### 2. Pattern Detection
Phân tích timeline của queries để tìm:
- Queries giống nhau chạy liên tiếp
- Trong cùng thread
- Với time gap nhỏ (< max_time_gap)
- Số lần lặp lại >= min_repetitions

### 3. Stack Trace Extraction
Extract call stack để identify source code location gây ra query-in-loop.

### 4. Report Generation
Tổng hợp findings với metrics về performance impact.

## 🎓 Use Cases

### 1. Code Review
```bash
# Check trace trước khi merge PR
python query_loop_detector.py pr_trace.trace
```

### 2. Performance Testing
```bash
# Test performance của feature mới
python query_loop_detector.py feature_test.trace --json-output results.json
```

### 3. CI/CD Integration
```bash
# Fail build nếu detect được query-in-loop
python query_loop_detector.py trace.trace || exit 1
```

### 4. Performance Monitoring
```bash
# Generate reports cho monitoring dashboard
python query_loop_detector.py daily_trace.trace --json-output metrics/$(date +%Y%m%d).json
```

## 🐛 Troubleshooting

### Error: "trace_processor_shell not found"
**Solution:** Download và đặt `trace_processor_shell` vào PATH:
```bash
curl -LO https://get.perfetto.dev/trace_processor
chmod +x trace_processor_shell
sudo mv trace_processor_shell /usr/local/bin/
```

### Không detect được queries
**Possible causes:**
1. Trace không có database events → Enable `atrace_categories: "database"`
2. Custom queries không có trace markers → Add `Trace.beginSection()`/`endSection()`
3. Time gap quá nhỏ → Tăng `--max-time-gap`

### Performance chậm với trace file lớn
**Solutions:**
- Giảm duration của trace capture
- Filter chỉ app package cần test: `atrace_apps: "com.your.app"`
- Tăng `--min-repetitions` để giảm false positives

## 🔍 Detection Algorithm

```python
def detect_pattern(queries):
    for each thread:
        for each query in thread:
            find consecutive similar queries where:
                - query_name matches (normalized)
                - time_gap < max_time_gap
                - count >= min_repetitions
            if found:
                extract stack trace
                calculate metrics
                report pattern
```

## 📚 Ví dụ thực tế

### Bad Pattern (Query in Loop)
```kotlin
// ❌ BAD: N+1 queries
fun loadUserDetails(userIds: List<Int>) {
    for (id in userIds) {
        val user = userDao.getUserById(id)  // 100 queries cho 100 users!
        // process user
    }
}
```

### Good Pattern (Batch Query)
```kotlin
// ✅ GOOD: Single batch query
fun loadUserDetails(userIds: List<Int>) {
    val users = userDao.getUsersByIds(userIds)  // 1 query
    // process users
}
```

Tool sẽ detect pattern đầu tiên và report:
```
Pattern: UserDao.getUserById
Occurrences: 100 times
Total Duration: 3000 ms
Source: UserRepository.kt:45
```

## 🚀 Next Steps

Sau khi detect được query-in-loop:

1. **Identify root cause:** Check source locations trong report
2. **Refactor code:** Convert sang batch queries
3. **Verify fix:** Capture trace mới và chạy lại tool
4. **Monitor:** Setup CI/CD để prevent regressions

## 📝 License

MIT License - Free to use and modify

## 🤝 Contributing

Contributions welcome! Areas for improvement:
- Support thêm database frameworks (Realm, ObjectBox)
- Better stack trace parsing
- Web-based visualization
- Integration với Android Studio plugin

## 📧 Support

Nếu gặp issues hoặc có questions, tạo issue trên GitHub repository.
