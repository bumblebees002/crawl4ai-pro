# Contributing to Crawl4AI Pro

Hey! Thanks for wanting to contribute to this project. I really appreciate it! 🙏

## How to Contribute

### Reporting Bugs

If you find a bug, please open an issue with:
- What you were trying to do
- What happened instead
- Steps to reproduce
- Your Python version and OS

### Suggesting Features

Got an idea? Open an issue and let's discuss it! I'm always looking for ways to make this better.

### Pull Requests

1. Fork the repo
2. Create a branch (`git checkout -b feature/cool-feature`)
3. Make your changes
4. Run the tests (`pytest tests/`)
5. Format your code (`black crawl4ai_pro/`)
6. Commit (`git commit -m 'Add cool feature'`)
7. Push (`git push origin feature/cool-feature`)
8. Open a PR

### Code Style

- Use Black for formatting
- Follow PEP 8
- Add docstrings to functions
- Keep it simple and readable

### Testing

Please add tests for new features. Run tests with:

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

## Development Setup

```bash
# Clone your fork
git clone https://github.com/YOUR_USERNAME/crawl4ai-pro.git
cd crawl4ai-pro

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install in dev mode
pip install -e ".[dev,all]"

# Run tests
pytest tests/
```

## Questions?

Feel free to open an issue or reach out. I'm happy to help!

Thanks again for contributing! 🎉
