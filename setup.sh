#!/bin/bash
# Setup script for Query-in-Loop Detector

set -e

echo "=================================="
echo "Query-in-Loop Detector Setup"
echo "=================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check Python version
echo "1. Checking Python version..."
if command -v python3 &> /dev/null; then
    PYTHON_VERSION=$(python3 --version)
    echo -e "${GREEN}✓${NC} Found: $PYTHON_VERSION"
else
    echo -e "${RED}✗${NC} Python 3 not found. Please install Python 3.7+"
    exit 1
fi

# Check for trace_processor_shell
echo ""
echo "2. Checking for trace_processor_shell..."
if command -v trace_processor_shell &> /dev/null; then
    echo -e "${GREEN}✓${NC} trace_processor_shell found in PATH"
elif [ -f "./trace_processor_shell" ]; then
    echo -e "${GREEN}✓${NC} trace_processor_shell found in current directory"
else
    echo -e "${YELLOW}!${NC} trace_processor_shell not found"
    echo ""
    read -p "Do you want to download it now? (y/n) " -n 1 -r
    echo ""
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo "Downloading trace_processor_shell..."
        
        # Detect OS
        if [[ "$OSTYPE" == "linux-gnu"* ]]; then
            PLATFORM="linux-amd64"
        elif [[ "$OSTYPE" == "darwin"* ]]; then
            PLATFORM="mac-amd64"
        else
            echo -e "${RED}✗${NC} Unsupported platform: $OSTYPE"
            echo "Please download manually from: https://get.perfetto.dev/trace_processor"
            exit 1
        fi
        
        # Download
        curl -LO "https://get.perfetto.dev/trace_processor"
        chmod +x trace_processor_shell
        
        # Try to move to /usr/local/bin if possible
        if [ -w "/usr/local/bin" ]; then
            mv trace_processor_shell /usr/local/bin/
            echo -e "${GREEN}✓${NC} Installed to /usr/local/bin/trace_processor_shell"
        else
            echo -e "${YELLOW}!${NC} Kept in current directory (no write access to /usr/local/bin)"
            echo "   You may need to run: sudo mv trace_processor_shell /usr/local/bin/"
        fi
    else
        echo "Please download manually from: https://get.perfetto.dev/trace_processor"
    fi
fi

# Make scripts executable
echo ""
echo "3. Setting permissions..."
chmod +x query_loop_detector.py
chmod +x test_detector.py
echo -e "${GREEN}✓${NC} Scripts are now executable"

# Run test
echo ""
echo "4. Running test..."
read -p "Do you want to run the test now? (y/n) " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
    python3 test_detector.py
fi

echo ""
echo "=================================="
echo "Setup Complete!"
echo "=================================="
echo ""
echo "Usage:"
echo "  ./query_loop_detector.py your_trace.trace"
echo ""
echo "For help:"
echo "  ./query_loop_detector.py --help"
echo ""
echo "See README.md for detailed documentation"
echo ""
