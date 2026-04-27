#!/bin/bash

echo "===========================================
TokenHub - Starting Server
==========================================="

cd "$(dirname "$0")"

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install -r requirements.txt

# Create database directory
mkdir -p database

# Copy .env.example to .env if it doesn't exist
if [ ! -f ".env" ]; then
    echo "Creating .env file from template..."
    cp .env.example .env
    echo ""
    echo "IMPORTANT: Please edit .env file and add your API keys!"
    echo ""
fi

# Start the server
echo ""
echo "Starting TokenHub API server..."
echo ""
echo "API Documentation: http://localhost:8000/docs"
echo ""
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
