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

# Install Python dependencies
echo ""
echo "2. Installing Python dependencies..."
if command -v pip3 &> /dev/null; then
    pip3 install -r requirements.txt
    echo -e "${GREEN}✓${NC} Dependencies installed successfully"
elif command -v pip &> /dev/null; then
    pip install -r requirements.txt
    echo -e "${GREEN}✓${NC} Dependencies installed successfully"
else
    echo -e "${RED}✗${NC} pip not found. Please install pip and run:"
    echo "   pip install -r requirements.txt"
    exit 1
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
