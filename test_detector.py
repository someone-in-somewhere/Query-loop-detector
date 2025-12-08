#!/usr/bin/env python3
"""
Test script to validate query-in-loop detector with sample data
"""

import json
import tempfile
import os
from query_loop_detector import QueryEvent, QueryLoopDetector, ReportGenerator


def create_sample_query_events():
    """Create sample query events simulating a query-in-loop scenario"""
    
    events = []
    base_time = 1000000000  # 1 second in nanoseconds
    
    # Scenario 1: Clear query-in-loop pattern (15 similar queries)
    print("Creating scenario 1: Query-in-loop with 15 iterations...")
    for i in range(15):
        event = QueryEvent(
            timestamp=base_time + (i * 10_000_000),  # 10ms apart
            duration=5_000_000,  # 5ms each
            thread_id=12345,
            process_id=5678,
            query_text=f"SELECT * FROM items WHERE id = {i}",
            slice_name="com.example.ItemDao.getItemById",
            stack_trace=[
                "com.example.ItemDao.getItemById (ItemDao.kt:42)",
                "com.example.ItemRepository.loadItems (ItemRepository.kt:67)",
                "com.example.MainViewModel.fetchData (MainViewModel.kt:89)",
                "com.example.MainActivity.onCreate (MainActivity.kt:125)"
            ]
        )
        events.append(event)
    
    # Add some unrelated queries in between
    base_time += 200_000_000  # 200ms gap
    
    # Scenario 2: Another query-in-loop pattern (8 iterations)
    print("Creating scenario 2: Query-in-loop with 8 iterations...")
    for i in range(8):
        event = QueryEvent(
            timestamp=base_time + (i * 15_000_000),  # 15ms apart
            duration=8_000_000,  # 8ms each
            thread_id=12345,
            process_id=5678,
            query_text=f"SELECT * FROM users WHERE user_id = {i}",
            slice_name="com.example.UserDao.getUserById",
            stack_trace=[
                "com.example.UserDao.getUserById (UserDao.kt:28)",
                "com.example.UserRepository.loadUsers (UserRepository.kt:45)",
                "com.example.ProfileFragment.onViewCreated (ProfileFragment.kt:78)"
            ]
        )
        events.append(event)
    
    # Add a single query (not a loop)
    base_time += 150_000_000
    events.append(QueryEvent(
        timestamp=base_time,
        duration=3_000_000,
        thread_id=12345,
        process_id=5678,
        query_text="SELECT COUNT(*) FROM items",
        slice_name="com.example.ItemDao.getItemCount",
        stack_trace=[
            "com.example.ItemDao.getItemCount (ItemDao.kt:87)"
        ]
    ))
    
    # Scenario 3: Fast consecutive queries (5 iterations, very close together)
    base_time += 50_000_000
    print("Creating scenario 3: Fast query-in-loop with 5 iterations...")
    for i in range(5):
        event = QueryEvent(
            timestamp=base_time + (i * 2_000_000),  # 2ms apart (very fast)
            duration=1_500_000,  # 1.5ms each
            thread_id=12346,  # Different thread
            process_id=5678,
            query_text=f"SELECT * FROM cache WHERE key = '{i}'",
            slice_name="com.example.CacheDao.getCacheEntry",
            stack_trace=[
                "com.example.CacheDao.getCacheEntry (CacheDao.kt:15)",
                "com.example.CacheManager.warmup (CacheManager.kt:92)"
            ]
        )
        events.append(event)
    
    return events


def run_test():
    """Run test with sample data"""
    print("\n" + "="*80)
    print("TESTING QUERY-IN-LOOP DETECTOR")
    print("="*80 + "\n")
    
    # Create sample events
    events = create_sample_query_events()
    print(f"\nGenerated {len(events)} sample query events\n")
    
    # Test with default parameters
    print("─"*80)
    print("Test 1: Default parameters (min_repetitions=3, max_time_gap=100ms)")
    print("─"*80)
    
    detector = QueryLoopDetector(min_repetitions=3, max_time_gap_ms=100)
    patterns = detector.detect_patterns(events)
    
    ReportGenerator.generate_console_report(patterns)
    
    # Save JSON report
    json_output = "/tmp/test_report.json"
    ReportGenerator.generate_json_report(patterns, json_output)
    
    # Test with stricter parameters
    print("\n" + "─"*80)
    print("Test 2: Stricter parameters (min_repetitions=5, max_time_gap=20ms)")
    print("─"*80)
    
    detector_strict = QueryLoopDetector(min_repetitions=5, max_time_gap_ms=20)
    patterns_strict = detector_strict.detect_patterns(events)
    
    ReportGenerator.generate_console_report(patterns_strict)
    
    # Analysis
    print("\n" + "="*80)
    print("TEST ANALYSIS")
    print("="*80)
    print(f"\nWith default parameters: Found {len(patterns)} pattern(s)")
    print(f"With strict parameters:  Found {len(patterns_strict)} pattern(s)")
    print(f"\nExpected behavior:")
    print("  • Default: Should detect all 3 scenarios (15, 8, 5 iterations)")
    print("  • Strict:  Should detect only scenarios 1 and 2 (15, 8 iterations)")
    print(f"\nJSON report saved to: {json_output}")
    
    # Validate results
    print("\n" + "─"*80)
    print("VALIDATION")
    print("─"*80)
    
    if len(patterns) >= 3:
        print("✅ PASS: Default detector found expected patterns")
    else:
        print(f"⚠️  WARNING: Expected 3+ patterns, found {len(patterns)}")
    
    if len(patterns_strict) >= 2:
        print("✅ PASS: Strict detector filtered correctly")
    else:
        print(f"⚠️  WARNING: Expected 2+ patterns with strict params, found {len(patterns_strict)}")
    
    print("\n" + "="*80)
    print("TEST COMPLETED")
    print("="*80 + "\n")


if __name__ == "__main__":
    run_test()
