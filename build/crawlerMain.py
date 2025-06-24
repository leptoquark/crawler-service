import crawlerLib as L
import crawlerConstants as C
import crawlerApi as A
import argparse
import yaml
import datetime
import time
import sys
import fastapi
import uvicorn
from fastapi.responses import JSONResponse
from fastapi import FastAPI
from contextlib import asynccontextmanager
import logging
import json

MAIN_VERSION = '1.1.0'

if __name__ == "__main__":
    try:
        runningConfig = None
        processedCount = 0

        startElapsedTime = time.time()
        startProcessTime = time.process_time()
        startDate = datetime.datetime.now()
        print("\nCrawler version {}/{}".format(MAIN_VERSION, C.LIB_VERSION))

        argParser = argparse.ArgumentParser()
        argParser.add_argument(
            "-u", "--url", help="specify URL to be inspected, format 'CodiceIPA;URL;Denominazione'. Superseedes any daemon specification")
        argParser.add_argument(
            "-U", "--urlS", help="specify the filename containing the URLS to be inspected, format 'CodiceIPA;URL;Denominazione', first row ALWAYS skipped. Superseedes any daemon specification")
        argParser.add_argument(
            "-d", "--daemon", help="running as a daemon, supersedes any -u/-U arguments", action='store_true')
        argParser.add_argument(
            "-v", "--verbose", help="runs in verbose mode", action='store_true')
        argParser.add_argument("-c", "--configfile",
                               help="specify configuration file")

        myArgs = argParser.parse_args()

        print("Running with args=%s\n" % myArgs)

        if myArgs.configfile:
            with open(myArgs.configfile, 'r') as file:
                startupParams = yaml.safe_load(file)
        else:
            print("Config file must be specified! - exiting!")
            exit()

        runningConfig = L.Config(startupParams)

        if myArgs.verbose:
            runningConfig.verbose = True
        else:
            runningConfig.verbose = False

        if not myArgs.url and not myArgs.urlS and not myArgs.daemon:
            if runningConfig.startupParams['server']['mode'] == 'cli':
                print("Please specify at least -u -U or -d")
                exit()
            elif runningConfig.startupParams['server']['mode'] == 'api':
                myArgs.daemon = True
            else:
                print("Server mode {} unknown".format(
                    runningConfig.startupParams['server']['mode']))
                exit()

        result = L.init_system(runningConfig)
        if result != C.RES_OK:
            print("Unable to init system!")
            exit()

        if myArgs.daemon:
            runningConfig.mode = 'api'
            A.app.runningConfig = runningConfig
            A.app.add_api_route('/crawl', A.crawl_page,
                                methods=['POST'], tags=["crawl"])
            A.app.add_api_route(
                '/inspect/{domain}', endpoint=A.inspect_home_page, methods=['GET'], tags=["inspect"])
            A.app.add_api_route('/shutdown', A.shutdown,
                                methods=['GET'], tags=["shutdown"])
            A.app.add_api_route('/', A.empty_call,
                                methods=['GET'], tags=["default"])

            uvicorn.run(A.app, host='0.0.0.0', port=runningConfig.startupParams['server']['listen'],
                        log_config='uvicorn_log.yaml')
            logging.info('Exiting...')
            exit()

        if myArgs.url:
            runningConfig.mode = 'cli'
            if (runningConfig.verbose):
                print("\nProcessing row ", myArgs.url)
            jsonResult = L.process_url(myArgs.url, runningConfig)
            if (result != C.RES_OK and result != C.ERR_WITHOUT_TAG):
                if runningConfig.verbose:
                    print("Error processing", myArgs.url)
            else:
                if runningConfig.verbose:
                    if (jsonResult['tagsExtracted'] is None) or (len((jsonResult['tagsExtracted'])) <= 0):
                        print("Tag not found in", myArgs.url)
                    else:
                        for tag in jsonResult['tagsExtracted']:
                            print("Found tag %s in %s" % (tag, myArgs.url))
            jsonResult['codiceIpa'] = 'N/A'
            jsonResult['denominazione'] = 'N/A'

            print('LOG;'+L.format_result(jsonResult, runningConfig))

        if myArgs.urlS:
            runningConfig.mode = 'cli'

            # no specific url, look for datafile
            dataset = open(myArgs.urlS, 'r')
            datafileRows = dataset.readlines()
            dataset.close()
            # loop through the single lines

            for datafileRow in datafileRows:
                processedCount += 1
                datafileRow = datafileRow.strip()
                if runningConfig.verbose:
                    print("\nProcessing row %s - %s" %
                          (processedCount, datafileRow))
                    # split the row into columns & pick the requested column
                columns = datafileRow.split(';')
                jsonResult = L.process_url(columns[2], runningConfig)
                jsonResult['denominazione'] = columns[1]
                jsonResult['codiceIpa'] = columns[0]
                if (result != C.RES_OK and result != C.ERR_WITHOUT_TAG):
                    if runningConfig.verbose:
                        print("Error processing", datafileRow)
                else:
                    if jsonResult['tagsExtracted'] is None or (len(jsonResult['tagsExtracted']) == 0):
                        if runningConfig.verbose:
                            print("Tag not found in", columns[2])
                    else:
                        for tag in jsonResult['tagsExtracted']:
                            if runningConfig.verbose:
                                print("Found tag %s in %s" % (tag, columns[2]))
                print('LOG;'+L.format_result(jsonResult, runningConfig))

    except yaml.YAMLError as e:
        if hasattr(e, 'problem_mark'):
            mark = e.problem_mark
            print("Error in config file %s - position: (%s:%s)" %
                  (myArgs.configfile, mark.line+1, mark.column+1))
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - main error is: ", type(e).__name__, str(e))
        exit()
    finally:
        print("\nHalting system")
        if runningConfig:
            L.halt_system(runningConfig)
        endElapsedTime = time.time()
        elapsedTime = endElapsedTime - startElapsedTime
        endProcessTime = time.process_time()
        processedTime = endProcessTime - startProcessTime
        endDate = datetime.datetime.now()
        print("\nElapsed time:", elapsedTime)
        print("Process time:", processedTime)
        print("Processed rows:", processedCount)
        print("Started at:", startDate)
        print("Ended at:", endDate)
        exit()
