#!/bin/sh

while :
do
	echo "Restarting server..."
	python3 crawlerMain.py -c crawlerConfig.yaml -d
	sleep 10
done
