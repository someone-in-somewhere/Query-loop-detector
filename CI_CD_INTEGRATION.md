# CI/CD Integration Examples

## GitHub Actions

### Basic Integration

Tạo file `.github/workflows/performance-check.yml`:

```yaml
name: Performance Check - Query in Loop Detection

on:
  pull_request:
    branches: [ main, develop ]
  push:
    branches: [ main ]

jobs:
  detect-query-loops:
    runs-on: ubuntu-latest
    
    steps:
    - name: Checkout code
      uses: actions/checkout@v3
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.9'
    
    - name: Download trace_processor
      run: |
        curl -LO https://get.perfetto.dev/trace_processor
        chmod +x trace_processor_shell
        sudo mv trace_processor_shell /usr/local/bin/
    
    - name: Download query-loop-detector
      run: |
        curl -LO https://raw.githubusercontent.com/your-repo/query-loop-detector/main/query_loop_detector.py
        chmod +x query_loop_detector.py
    
    - name: Set up Android SDK
      uses: android-actions/setup-android@v2
    
    - name: Build and install app
      run: |
        ./gradlew assembleDebug
        adb install -r app/build/outputs/apk/debug/app-debug.apk
    
    - name: Capture Perfetto trace
      run: |
        # Start trace recording
        adb shell perfetto \
          -c - --txt \
          -o /data/misc/perfetto-traces/test.trace <<EOF
        buffers: {
            size_kb: 63488
            fill_policy: RING_BUFFER
        }
        data_sources: {
            config {
                name: "linux.ftrace"
                ftrace_config {
                    atrace_categories: "dalvik"
                    atrace_categories: "database"
                    atrace_apps: "com.example.app"
                }
            }
        }
        duration_ms: 30000
        EOF
        
        # Run automated tests while tracing
        ./gradlew connectedAndroidTest &
        
        # Wait for trace to complete
        sleep 30
        
        # Pull trace file
        adb pull /data/misc/perfetto-traces/test.trace ./test.trace
    
    - name: Run query-loop detector
      id: detector
      run: |
        python3 query_loop_detector.py test.trace \
          --min-repetitions 3 \
          --max-time-gap 100 \
          --json-output report.json
      continue-on-error: true
    
    - name: Upload trace artifact
      if: always()
      uses: actions/upload-artifact@v3
      with:
        name: perfetto-trace
        path: test.trace
    
    - name: Upload report artifact
      if: always()
      uses: actions/upload-artifact@v3
      with:
        name: query-loop-report
        path: report.json
    
    - name: Comment PR with results
      if: github.event_name == 'pull_request'
      uses: actions/github-script@v6
      with:
        script: |
          const fs = require('fs');
          
          let report = {};
          try {
            report = JSON.parse(fs.readFileSync('report.json', 'utf8'));
          } catch (e) {
            report = { summary: { total_patterns: 0 } };
          }
          
          const patternCount = report.summary.total_patterns;
          const emoji = patternCount === 0 ? '✅' : '⚠️';
          
          let comment = `${emoji} **Query-in-Loop Detection Report**\n\n`;
          
          if (patternCount === 0) {
            comment += '🎉 No query-in-loop patterns detected!\n';
          } else {
            comment += `Found **${patternCount}** potential query-in-loop pattern(s):\n\n`;
            
            report.patterns.forEach((pattern, i) => {
              comment += `### Pattern ${i + 1}: \`${pattern.query_pattern}\`\n`;
              comment += `- Occurrences: ${pattern.occurrences}\n`;
              comment += `- Total Duration: ${pattern.total_duration_ms.toFixed(2)} ms\n`;
              comment += `- Impact: ${pattern.total_duration_ms > 100 ? '🔴 HIGH' : '🟡 MEDIUM'}\n\n`;
            });
            
            comment += '\n📊 [View detailed report](../actions/runs/${{ github.run_id }})\n';
          }
          
          github.rest.issues.createComment({
            issue_number: context.issue.number,
            owner: context.repo.owner,
            repo: context.repo.repo,
            body: comment
          });
    
    - name: Fail if patterns detected
      if: steps.detector.outcome == 'failure'
      run: |
        echo "::error::Query-in-loop patterns detected! Review the report."
        exit 1
```

### Advanced Integration with Thresholds

```yaml
name: Performance Check with Thresholds

on:
  pull_request:
    branches: [ main ]

jobs:
  performance-check:
    runs-on: ubuntu-latest
    
    steps:
    # ... previous steps ...
    
    - name: Run detector with threshold check
      run: |
        python3 query_loop_detector.py test.trace \
          --json-output report.json
        
        # Check thresholds
        python3 <<EOF
        import json
        import sys
        
        with open('report.json') as f:
            report = json.load(f)
        
        patterns = report['patterns']
        
        # Threshold configuration
        MAX_PATTERNS = 2
        MAX_DURATION_MS = 500
        MAX_OCCURRENCES = 10
        
        violations = []
        
        if len(patterns) > MAX_PATTERNS:
            violations.append(f"Too many patterns: {len(patterns)} > {MAX_PATTERNS}")
        
        for p in patterns:
            if p['total_duration_ms'] > MAX_DURATION_MS:
                violations.append(
                    f"{p['query_pattern']}: duration {p['total_duration_ms']:.2f}ms > {MAX_DURATION_MS}ms"
                )
            if p['occurrences'] > MAX_OCCURRENCES:
                violations.append(
                    f"{p['query_pattern']}: occurrences {p['occurrences']} > {MAX_OCCURRENCES}"
                )
        
        if violations:
            print("❌ Performance thresholds violated:")
            for v in violations:
                print(f"  • {v}")
            sys.exit(1)
        else:
            print("✅ All performance thresholds passed")
        EOF
```

## GitLab CI

### `.gitlab-ci.yml`

```yaml
stages:
  - build
  - test
  - performance

performance:query-loops:
  stage: performance
  image: ubuntu:latest
  
  before_script:
    - apt-get update && apt-get install -y python3 python3-pip curl adb
    - curl -LO https://get.perfetto.dev/trace_processor
    - chmod +x trace_processor_shell
    - mv trace_processor_shell /usr/local/bin/
  
  script:
    # Build and install app
    - ./gradlew assembleDebug
    - adb install -r app/build/outputs/apk/debug/app-debug.apk
    
    # Capture trace
    - |
      adb shell perfetto \
        -c - --txt \
        -o /data/misc/perfetto-traces/ci.trace <<EOF
      buffers: { size_kb: 63488 }
      data_sources: {
          config {
              name: "linux.ftrace"
              ftrace_config {
                  atrace_categories: "database"
                  atrace_apps: "com.example.app"
              }
          }
      }
      duration_ms: 30000
      EOF
    
    - sleep 30
    - adb pull /data/misc/perfetto-traces/ci.trace ./trace.trace
    
    # Run detector
    - python3 query_loop_detector.py trace.trace --json-output report.json
  
  artifacts:
    when: always
    paths:
      - trace.trace
      - report.json
    reports:
      junit: report.json
  
  allow_failure: false
```

## Jenkins Pipeline

### `Jenkinsfile`

```groovy
pipeline {
    agent any
    
    environment {
        ANDROID_HOME = '/opt/android-sdk'
        TRACE_FILE = 'perfetto_trace.trace'
        REPORT_FILE = 'query_loop_report.json'
    }
    
    stages {
        stage('Setup') {
            steps {
                sh '''
                    curl -LO https://get.perfetto.dev/trace_processor
                    chmod +x trace_processor_shell
                    sudo mv trace_processor_shell /usr/local/bin/
                '''
            }
        }
        
        stage('Build') {
            steps {
                sh './gradlew assembleDebug'
            }
        }
        
        stage('Capture Trace') {
            steps {
                script {
                    // Install app
                    sh 'adb install -r app/build/outputs/apk/debug/app-debug.apk'
                    
                    // Start trace
                    sh """
                        adb shell perfetto \\
                          -c - --txt \\
                          -o /data/misc/perfetto-traces/jenkins.trace <<EOF
                        buffers: { size_kb: 63488 }
                        data_sources: {
                            config {
                                name: "linux.ftrace"
                                ftrace_config {
                                    atrace_categories: "database"
                                    atrace_apps: "${env.APP_PACKAGE}"
                                }
                            }
                        }
                        duration_ms: 30000
                        EOF
                    """
                    
                    // Run tests
                    sh './gradlew connectedAndroidTest &'
                    
                    // Wait and pull trace
                    sleep 30
                    sh "adb pull /data/misc/perfetto-traces/jenkins.trace ${TRACE_FILE}"
                }
            }
        }
        
        stage('Analyze') {
            steps {
                script {
                    def exitCode = sh(
                        script: """
                            python3 query_loop_detector.py ${TRACE_FILE} \\
                                --json-output ${REPORT_FILE}
                        """,
                        returnStatus: true
                    )
                    
                    // Parse report
                    def report = readJSON file: REPORT_FILE
                    def patternCount = report.summary.total_patterns
                    
                    if (patternCount > 0) {
                        currentBuild.result = 'UNSTABLE'
                        
                        // Send notification
                        emailext(
                            subject: "Query-in-Loop Detected in ${env.JOB_NAME} #${env.BUILD_NUMBER}",
                            body: """
                                Found ${patternCount} query-in-loop pattern(s).
                                
                                View report: ${env.BUILD_URL}artifact/${REPORT_FILE}
                            """,
                            to: "${env.TEAM_EMAIL}"
                        )
                    }
                }
            }
        }
    }
    
    post {
        always {
            archiveArtifacts artifacts: "${TRACE_FILE},${REPORT_FILE}", allowEmptyArchive: true
        }
    }
}
```

## Bitbucket Pipelines

### `bitbucket-pipelines.yml`

```yaml
image: ubuntu:latest

pipelines:
  pull-requests:
    '**':
      - step:
          name: Query-in-Loop Detection
          caches:
            - pip
          script:
            - apt-get update && apt-get install -y python3 curl adb
            - curl -LO https://get.perfetto.dev/trace_processor
            - chmod +x trace_processor_shell && mv trace_processor_shell /usr/local/bin/
            
            # Build and test
            - ./gradlew assembleDebug
            - adb install -r app/build/outputs/apk/debug/app-debug.apk
            
            # Capture trace (simplified)
            - adb shell perfetto -o /data/misc/perfetto-traces/bb.trace -t 30s database
            - adb pull /data/misc/perfetto-traces/bb.trace ./trace.trace
            
            # Analyze
            - python3 query_loop_detector.py trace.trace --json-output report.json
          artifacts:
            - trace.trace
            - report.json
```

## Local Pre-commit Hook

Tạo `.git/hooks/pre-commit`:

```bash
#!/bin/bash

echo "Running query-in-loop check..."

# Check if there's a recent trace file
TRACE_FILE="app/perfetto_trace.trace"

if [ ! -f "$TRACE_FILE" ]; then
    echo "⚠️  No trace file found. Skipping check."
    echo "   Capture a trace before committing performance-critical changes."
    exit 0
fi

# Check trace age (skip if older than 1 hour)
if [ $(find "$TRACE_FILE" -mmin +60 | wc -l) -eq 1 ]; then
    echo "⚠️  Trace file is old. Please capture a fresh trace."
    exit 0
fi

# Run detector
python3 tools/query_loop_detector.py "$TRACE_FILE" --json-output /tmp/report.json

if [ $? -ne 0 ]; then
    echo "❌ Query-in-loop patterns detected!"
    echo "   Review the patterns before committing."
    echo ""
    
    # Show summary
    python3 -c "
import json
with open('/tmp/report.json') as f:
    r = json.load(f)
    for p in r['patterns'][:3]:
        print(f\"  • {p['query_pattern']}: {p['occurrences']} times, {p['total_duration_ms']:.1f}ms\")
"
    
    echo ""
    read -p "Continue anyway? (y/n) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

echo "✅ Query-in-loop check passed"
```

## Integration with Monitoring Tools

### Datadog Integration

```python
#!/usr/bin/env python3
"""Send query-loop metrics to Datadog"""

import json
import sys
from datadog import initialize, api

options = {
    'api_key': 'YOUR_API_KEY',
    'app_key': 'YOUR_APP_KEY'
}
initialize(**options)

with open('report.json') as f:
    report = json.load(f)

# Send metrics
for pattern in report['patterns']:
    api.Metric.send(
        metric='android.query_loop.occurrences',
        points=pattern['occurrences'],
        tags=[
            f"pattern:{pattern['query_pattern']}",
            f"thread:{pattern['thread_id']}"
        ]
    )
    
    api.Metric.send(
        metric='android.query_loop.duration_ms',
        points=pattern['total_duration_ms'],
        tags=[f"pattern:{pattern['query_pattern']}"]
    )
```

### Grafana Dashboard

```json
{
  "dashboard": {
    "title": "Android Query-in-Loop Monitoring",
    "panels": [
      {
        "title": "Query Loop Patterns Detected",
        "targets": [
          {
            "expr": "sum(android_query_loop_count) by (pattern)"
          }
        ]
      },
      {
        "title": "Performance Impact (ms)",
        "targets": [
          {
            "expr": "sum(android_query_loop_duration_ms) by (pattern)"
          }
        ]
      }
    ]
  }
}
```

## Best Practices

1. **Run on every PR** - Catch issues early
2. **Set clear thresholds** - Define acceptable limits
3. **Archive traces** - Keep for historical analysis
4. **Notify teams** - Alert on new patterns
5. **Track trends** - Monitor over time
6. **Fail builds** - Block merges if critical issues found
7. **Document exceptions** - Some patterns may be acceptable
