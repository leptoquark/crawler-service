#!/bin/bash
docker compose rm -f -s -v crawler
docker compose up -d crawler
docker compose logs -f crawler

