#!/usr/bin/env python3
"""
setup.py for cli-anything-photoshop

Install with: pip install -e .
"""

from setuptools import setup, find_namespace_packages

with open("cli_anything/photoshop/README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="cli-anything-photoshop",
    version="1.0.0",
    author="cli-anything contributors",
    author_email="",
    description="CLI harness for Adobe Photoshop - drives the running Photoshop via ExtendScript (osascript do javascript). Requires: Adobe Photoshop on macOS",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/HKUDS/CLI-Anything",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Topic :: Multimedia :: Graphics :: Editors",
        "Operating System :: MacOS",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
    ],
    python_requires=">=3.10",
    install_requires=[
        "click>=8.0.0",
        "prompt-toolkit>=3.0.0",
        "Pillow>=10.0.0",  # layer place: measure native size / EXIF orientation
    ],
    extras_require={
        "dev": [
            "pytest>=7.0.0",
            "Pillow>=10.0.0",
            "numpy>=1.24.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "cli-anything-photoshop=cli_anything.photoshop.photoshop_cli:main",
        ],
    },
    package_data={
        "cli_anything.photoshop": ["skills/*.md"],
    },
    include_package_data=True,
    zip_safe=False,
)
