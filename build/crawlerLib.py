##
#
#  release notes 3.1.0:
#  - added user agent to chrome session
#  - driver quit not always called used try/finally
#
#  release notes 3.0.1:
#  - fixed bug in timedelta handling
#
#  release notes 3.0.0:
#  - openapi fully implemented
#
#  release notes 2.3.0:
#  - multi-keyword search capabilities (es. amministrazione trasparente / società trasparente)
#
#  release notes 2.2.0:
#  - different strategy for absolute path construction. If schema is missing, then add baseurl
#  - fuzzy matching - Levenshtein distance
#  - screensaving in png format
#  - newlines removal from log string
#
#  release notes 2.1.0:
#  - http redirection has been moved to native get requests
#  - http head is no more evaluated, handle redirection by difference between url requested and url get
#  - refactoring of jsonResult
#  - bug fixing on log formatting and error handling conditions
#
#
#  release notes 1.0.0:
#  - performance improving: use beautifulsoup for first level parsing and selenium for dom/xpath parsing in case of failure
#
##


from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver import DesiredCapabilities
from pprint import pprint
from bs4 import BeautifulSoup
import time
import validators
import re
import sys
import requests
import urllib3
import platform
import io
import time
from datetime import datetime
from minio import Minio
from minio.error import S3Error
import uuid
import base64
import crawlerConstants as C
from thefuzz import fuzz as fuzzy


####################################################
def listen_api():
    return C.RES_OK
####################################################


####################################################
def concat_host_path(host, path):
    if (host[-1] == '/' and path[0] == '/'):
        # both have /, remove one
        return host[:-1]+path
    else:
        if (host[-1] == '/' or path[0] == '/'):
            # only one of them has / , concatenates
            return host + path
        else:
            # none of them has /, add it
            return host + '/' + path
####################################################


####################################################
class Config():
    def __init__(self, startupParams) -> None:
        self.startupParams = startupParams
        self.verbose = False
        self.driver = None
        self.mode = None
        self.objectStore = None
####################################################


####################################################
def normalize_string(string):
    string = string.lower()
    return " ".join(string.split())
####################################################


####################################################
def string_match(str1, str2, method):
    if method == 'exactCaseInsensitive':
        if (normalize_string(str1) == normalize_string(str2)):
            return 1.0
        else:
            return 0.0
    if method == 'simpleRatio':
        score = int(fuzzy.ratio(str1, str2)) / 100
        return score
    elif method == 'partialRatio':
        score = int(fuzzy.partial_ratio(str1, str2)) / 100
        return score
    elif method == 'tokenSortRatio':
        score = int(fuzzy.token_sort_ratio(str1, str2)) / 100
        return score
    elif method == 'tokenSetRatio':
        score = int(fuzzy.token_set_ratio(str1, str2)) / 100
        return score
    return 0.0

####################################################


####################################################
def beautiful_soup_extract_img(content, tag, fuzzyMethod, fuzzyMinimumScore):
    try:
        # parse the stream, search for a case insensitive matching of tag IMG, append all occurrences to the return value
        hrefTags = []
        hrefScores = []
        soup = BeautifulSoup(content, "html.parser")
        imgTags = soup.find_all('img')
        for imgTag in imgTags:
            if imgTag.get('alt'):
                score = string_match(imgTag.get('alt'), tag, fuzzyMethod)
                if score >= fuzzyMinimumScore:
                    # alt found, append to results - sometimes href is null, check before append
                    if imgTag.get('alt') not in hrefTags:
                        hrefTags.append(imgTag.get('alt'))
                        hrefScores.append(score)
        if len(hrefTags):
            return C.RES_WITH_TAG, hrefTags, hrefScores
        else:
            return C.ERR_WITHOUT_TAG, hrefTags, hrefScores
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - beautiful_soup_extract_img error is: ",
              type(e).__name__, str(e))
        return C.ERR_BS_EXTRACT_IMG, hrefTags, hrefScores
####################################################

####################################################
def beautiful_soup_extract(content, tags, fuzzyMethod, fuzzyMinimumScore):
    try:
        # parse the stream, search for a case insensitive matching of tag, append all occurrences to the return value
        hrefTags = []
        hrefScores = []
        hrefLabels = []
        soup = BeautifulSoup(content, "html.parser")
        aTags = soup.find_all('a')

        # print("atags",aTags)
        for aTag in aTags:
            # print ("BS", aTag.get_text())
            for tag in tags:
                score = string_match(aTag.get_text(), tag, fuzzyMethod)
                # print ("BS", aTag.get_text(), score, fuzzyMinimumScore)

                if score >= fuzzyMinimumScore:
                    # tag found, append to results - sometimes href is null, check before append
                    if aTag.get('href'):
                        if aTag.get('href') not in hrefTags:
                            hrefTags.append(aTag.get('href'))
                            hrefScores.append(score)
                            hrefLabels.append(tag+"/"+aTag.get_text())
        if len(hrefTags):
            return C.RES_WITH_TAG, hrefTags, hrefScores, hrefLabels
        else:
            return C.ERR_WITHOUT_TAG, hrefTags, hrefScores, hrefLabels
        # imgTags = soup.find_all('img')
        # for imgTag in imgTags:
        #   if imgTags.get('alt'):
        #     if normalize_string(imgTag.get('alt')) == tag:

    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - beautiful_soup_extract error is: ",
              type(e).__name__, str(e))
        return C.ERR_BS_EXTRACT, hrefTags, hrefScores, hrefLabels
####################################################


####################################################
def dom_walk_extract(driver, tags, fuzzyMethod, fuzzyMinimumScore):
    try:
        # parse the stream, search for a case insensitive matching of tag, append all occurrences to the return value
        hrefTags = []
        hrefScores = []
        hrefLabels = []

        # findList = driver.find_elements( By.XPATH, "//*"  )    oppure "//img[@alt!='']"
        findList = driver.find_elements(By.XPATH, "//a[@href!='']")
        for element in findList:
            # print ("TT", element.text)

            if element and element.text:
                # the anchor has a text, let's check it
                elementText = normalize_string(element.text.lower())
                for tag in tags:
                    score = string_match(element.text, tag, fuzzyMethod)
                    if score >= fuzzyMinimumScore:
                        # found it,
                        if (element.is_enabled()):
                            if (element.get_attribute('href')):
                                hrefTags.append(element.get_attribute('href'))
                                hrefScores.append(score)
                                hrefLabels.append(tag+"/"+element.text)
                                return C.RES_WITH_TAG, hrefTags, hrefScores, hrefLabels
            else:
                # no text, it's an anchor with img?
                inner = element.get_attribute('innerHTML')
                for tag in tags:
                    result, dummyTags, score = beautiful_soup_extract_img(
                        inner, tag, fuzzyMethod, fuzzyMinimumScore)
                    if (result == C.RES_WITH_TAG):
                        hrefTags.append(element.get_attribute('href'))
#            hrefScores.append(score)
                        hrefScores = score
                        hrefLabels.append(tag+"/"+element.text)
                        return C.ERR_WITH_IMGALT, hrefTags, hrefScores, hrefLabels
        if len(hrefTags):
            return C.RES_WITH_TAG, hrefTags, hrefScores, hrefLabels
        else:
            return C.ERR_WITHOUT_TAG, hrefTags, hrefScores, hrefLabels
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - dom_walk_extract error is: ",
              type(e).__name__, str(e))
        return C.ERR_DOMWALK_EXTRACT, hrefTags, hrefScores, hrefLabels
####################################################


####################################################
def format_result(jsonLogResult, runningConfig):
    try:
        timerStr = ''
        hrefStr = ''
        objectsStr = ''
        for strategy in runningConfig.startupParams['crawler']['strategies']:
            timerStr = timerStr + "{:.2f}".format(jsonLogResult[strategy]['strategyTimer']) + ';' + str(
                jsonLogResult[strategy]['strategyResult']) + ';'
            objectsStr = objectsStr + jsonLogResult[strategy]['realUrl'] + ";" + jsonLogResult[strategy]['objectId'] + ";" + \
                jsonLogResult[strategy]['objectTag'] + ";" + jsonLogResult[strategy]['bucket'] + \
                ";" + str(jsonLogResult[strategy]['objectResult']) + ";"
        timerStr = timerStr[:-1]
        objectsStr = objectsStr[:-1]
        if jsonLogResult['tagsExtracted'] is not None:
            for i in range(len(jsonLogResult['tagsExtracted'])):
                hrefStr = hrefStr + str(jsonLogResult['tagsScores'][i]) + ';' + str(
                    jsonLogResult['tagsLabels'][i]) + ';' + jsonLogResult['tagsExtracted'][i] + ';'
            hrefStr = hrefStr[:-1]
        date = datetime.fromtimestamp(jsonLogResult['searchDate'])
        formatStr = "{};{};{};{};{};{};{};{};{};{};{};{};{}".format(
            jsonLogResult['result'],
            date,
            #      str(jsonLogResult['processingTime'].total_seconds()),
            "{:.2f}".format(jsonLogResult['processingTime'].total_seconds()),
            jsonLogResult['codiceIpa'],
            jsonLogResult['denominazione'],

            jsonLogResult['url'],
            jsonLogResult['winningStrategy'],
            timerStr,
            objectsStr,
            jsonLogResult['screenShotId'],
            jsonLogResult['screenShotResult'],
            jsonLogResult['tagsFound'],
            hrefStr)
        formatStr = formatStr.replace("\r\n", " ").replace("\n", " ")
        return formatStr
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - format_result error is: ", type(e).__name__, str(e))
        return ''
####################################################


####################################################
def gen_uuid():
    return str(uuid.uuid4())
####################################################


####################################################
def save_object(content, bucket, runningConfig, metadata, contentType):
    try:
        if (runningConfig.objectStore is not None):
            # Upload data with metadata.
            objectId = gen_uuid()
            if isinstance(content, str):
                byteContent = content.encode('utf-8')
            else:
                byteContent = content
            result = runningConfig.objectStore.put_object(bucket, objectId, io.BytesIO(
                byteContent), len(byteContent), metadata=metadata, content_type=contentType)
            return C.RES_OK, result._etag, result._object_name
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - save_object error is: ", type(e).__name__, str(e))
        return C.ERR_OBJECTSTORE, None, None
    return C.RES_OBJECTSTORE, None, None
####################################################


####################################################
def normalize_url(realUrl, href):
    # verify that is an absolute path - sometimes urls are relatives and we need to add the host part
    # needs to be improved, sometimes hosts and host/URL are summed, check if the url is http-starting
    # if href.find(realUrl) < 0:
    if re.match(r'(http|https):\/\/', href) is None:
        if realUrl[-1] == '/' and href[0] == '/':
            href = realUrl[:-1] + href
        else:
            if realUrl[-1] == '/' or href[0] == '/':
                href = realUrl + href
            else:
                href = realUrl + '/' + href
    return href
####################################################


####################################################
def save_screenshot():
    return C.RES_OK
####################################################


####################################################
def get_page(url, method, saveObject, saveScreenshot, runningConfig):
    localDriver = None
    try:
        jsonResult = {
            'htmlPage': '',
            'length': '',
            'url': url,
            'requestedUrl': url,
            'realUrl': '',
            'objectBucket': '',
            'objectId': '',
            'objectResult': '',
            'screenshotBucket': '',
            'screenShotId': '',
            'screenShotResult': '',
            'result': '',
            'message': '',
        }

        if method not in ['httpStream', 'htmlSource']:
            # check if method is known
            jsonResult['result'] = C.ERR_UNKNOWN_STRATEGY
            jsonResult['message'] = 'Unknown method: '+method
            return jsonResult
        else:
            if method == 'httpStream':
                headers = C.HEADERS
                try:
                    request = requests.get(jsonResult['requestedUrl'], verify=False, headers=headers, timeout=runningConfig.startupParams['webdriver']['getTimeout'])
                except:
                    try:
                        request = requests.get("http://" + jsonResult['requestedUrl'], verify=False, headers=headers, timeout=runningConfig.startupParams['webdriver']['getTimeout'])
                        jsonResult['requestedUrl'] = "http://" + jsonResult['requestedUrl']
                    except:
                        request = requests.get("https://" + jsonResult['requestedUrl'], verify=False, headers=headers, timeout=runningConfig.startupParams['webdriver']['getTimeout'])
                        jsonResult['requestedUrl'] = "https://" + jsonResult['requestedUrl']
                pageSource = request.content
                jsonResult['realUrl'] = request.url
                jsonResult['htmlPage'] = str(base64.b64encode(pageSource))
                jsonResult['result'] = C.RES_OK

            if method == 'htmlSource':
                # known method, let's check schema in url request and eventually add it
                if re.match(r'(http|https):\/\/', jsonResult['requestedUrl']) is None:
                    # if missing, insert schema
                    jsonResult['requestedUrl'] = "http://" + jsonResult['requestedUrl']

                localDriver = driver_set_options(runningConfig)
                print("HTMLSource requested URL: ", jsonResult['requestedUrl'])
                localDriver.get(jsonResult['requestedUrl'])
                time.sleep(runningConfig.startupParams['webdriver']['pageLoadWait'])
                # looking for http-equiv="refresh" and waiting                
                pageSource = localDriver.page_source

                if re.search('http-equiv=[\"\']*refresh', pageSource):
                    time.sleep(runningConfig.startupParams['webdriver']['implicitWait'])
                    if (runningConfig.verbose):
                        print("Waiting",runningConfig.startupParams['webdriver']['implicitWait'],"seconds for refresh...")
                jsonResult['realUrl'] = str(localDriver.current_url)
                pageSource = localDriver.find_element(
                    By.XPATH, "//*").get_attribute("outerHTML")
                jsonResult['htmlPage'] = str(
                    base64.b64encode(pageSource.encode('utf-8')))
                jsonResult['result'] = C.RES_OK

                if (runningConfig.verbose):
                    print("PAGE SOURCE START: ",pageSource," PAGE SOURCE END")

            jsonResult['length'] = len(jsonResult['htmlPage'])
            
            if (jsonResult['length'] > runningConfig.startupParams['webdriver']['maxLength']):
                jsonResult['htmlPage'] = "";
                jsonResult['result'] = C.ERR_PROCESS_URL;

            if (runningConfig.verbose) and (jsonResult['realUrl'] != url):
                print(method, "real url for ", url,
                      "is:", jsonResult['realUrl'])

            if saveObject:
                # for objectStorage
                metadata = {
                    "strategy": method, 'url': jsonResult['url'], 'realUrl': jsonResult['realUrl'], }
                jsonResult['objectBucket'] = method.lower()
                jsonResult['objectResult'], dummy, jsonResult['objectId'] = save_object(jsonResult['htmlPage'],
                                                                                        jsonResult['objectBucket'], runningConfig, metadata, 'application/octet-stream')

            if saveScreenshot:
                if method == 'htmlSource':
                    screenshotBinary = localDriver.get_screenshot_as_png()
                    jsonResult['screenshotBucket'] = 'screenshot'
                    jsonResult['screenShotResult'], dummy, jsonResult['screenShotId'] = save_object(
                        screenshotBinary, jsonResult['screenshotBucket'], runningConfig, metadata, 'image/png')
                else:
                    jsonResult['result'] = C.ERR_NO_SCREENAVAILABLE
                    jsonResult['message'] = 'Screenshot unavailable with this method'
            if method == 'htmlSource':
                close_driver(localDriver)        
            return jsonResult
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - get_page error is: ", type(e).__name__, str(e))
        jsonResult['message'] = "Error {} at {}:{} is {} {}".format(
            str(exception_type), filename, str(line_number), type(e).__name__, str(e))
        jsonResult['result'] = C.ERR_CONNECTERROR_URL
        return jsonResult
    finally:
        close_driver(localDriver)
    return jsonResult
####################################################


####################################################
def process_url(url, runningConfig):
    localDriver = None
    try:

        jsonResult = {
            'codiceIpa': '',
            'denominazione': '',
            'result': '',
            'url': url,
            'processingTime': datetime.now(),
            'winningStrategy': '',
            'tagsFound': 0,
            'tagsExtracted': [],
            'tagsScores': [],
            'tagsLabels': [],
            'screenShotId': '',
            'screenShotResult': '',
            'searchDate': time.time(),
            'schemaUrl': ''
        }

        # init timers
        strategyArray = {}
        for strategy in runningConfig.startupParams['crawler']['strategies']:
            # init strategyArray results
            strategyArray[strategy] = {}
            strategyArray[strategy]['strategyTimer'] = 0.0
            strategyArray[strategy]['strategyResult'] = ''
            strategyArray[strategy]['objectId'] = ''
            strategyArray[strategy]['objectTag'] = ''
            strategyArray[strategy]['objectResult'] = ''
            strategyArray[strategy]['bucket'] = ''
            strategyArray[strategy]['realUrl'] = ''
            jsonResult[strategy] = strategyArray[strategy]

        schemaUrl = url
        if re.match(r'(http|https):\/\/', schemaUrl) is None:
            # if missing, insert schema
            schemaUrl = "http://"+schemaUrl
        if (schemaUrl[-1] != '/'):
            # add ending slash
            schemaUrl += '/'

        if check_url(schemaUrl) is None:
            # check before starting scraping, for speedness
            jsonResult['result'] = C.ERR_INVALID_URL
            jsonResult['processingTime'] = datetime.now() - \
                jsonResult['processingTime']
            return jsonResult
        else:
            jsonResult['schemaUrl'] = schemaUrl

        screenshotSaved = False
        seleniumLoaded = False
        for strategy in runningConfig.startupParams['crawler']['strategies']:
            strategyFound = False
            jsonResult[strategy]['strategyTimer'] = time.process_time()
            metadata = {"strategy": strategy, 'url': url}  # for objectStorage
            bucket = strategy.lower()  # for objectStorage
            if strategy == 'httpStream':  # HTTPSTREAM ##############################################
                if (runningConfig.verbose):
                    print("Doing strategy", strategy)
                # first try, use BS4 on native stream for speedness
                strategyFound = True
                headers = C.HEADERS
                request = requests.get(schemaUrl, verify=False, headers=headers,
                                       timeout=runningConfig.startupParams['webdriver']['getTimeout'])
                pageSource = request.content
                jsonResult[strategy]['realUrl'] = str(request.url)
                if (runningConfig.verbose) and (jsonResult[strategy]['realUrl'] != url):
                    print(strategy, "real url is:",
                          jsonResult[strategy]['realUrl'])
                jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'] = beautiful_soup_extract(pageSource,
                                            runningConfig.startupParams['extractData']['tags'],
                                            runningConfig.startupParams['extractData']['matchMethod'],
                                            runningConfig.startupParams['extractData']['matchScore'])

                if runningConfig.startupParams['storeData'][strategy]:
                    encodedContent = base64.b64encode(pageSource)
                    jsonResult[strategy]['objectResult'],  jsonResult[strategy]['objectTag'],  jsonResult[strategy]['objectId'] = save_object(encodedContent,
                                                                                                                                              bucket, runningConfig, metadata, 'application/octet-stream')
                    jsonResult[strategy]['bucket'] = bucket

                if not screenshotSaved and runningConfig.startupParams['storeData']['screenShot'] == 'always':
                    runningConfig.driver.get(jsonResult[strategy]['realUrl'])
                    screenshotBinary = runningConfig.driver.get_screenshot_as_png()
                    jsonResult['screenShotResult'], jsonResult['screenShotId'], dummy = save_object(
                        screenshotBinary, 'screenshot', runningConfig, metadata, 'image/png')
                    screenshotSaved = True

            if strategy == 'htmlSource':  # HTMLSOURCE ##############################################
                if (runningConfig.verbose):
                    print("Doing strategy", strategy)
                strategyFound = True
                # no errors, but empty list... we have to ask to Selenium to save the world..
                localDriver = driver_set_options(runningConfig)
                localDriver.get(schemaUrl)
                # looking for http-equiv="refresh" and waiting
                pageSource = localDriver.page_source
                if re.search('http-equiv=[\"\']*refresh', pageSource):
                    time.sleep(runningConfig.startupParams['webdriver']['implicitWait'])
                    if (runningConfig.verbose):
                        print("Waiting",runningConfig.startupParams['webdriver']['implicitWait'],"seconds for refresh...")
                seleniumLoaded = True
                jsonResult[strategy]['realUrl'] = str(
                    localDriver.current_url)
                pageSource = localDriver.find_element(
                    By.XPATH, "//*").get_attribute("outerHTML")
                jsonResult[strategy]['strategyResult'], 
                jsonResult['tagsExtracted'], 
                jsonResult['tagsScores'], 
                jsonResult['tagsLabels'] = beautiful_soup_extract(pageSource,
                    runningConfig.startupParams['extractData'][
                        'tags'], runningConfig.startupParams['extractData']['matchMethod'],
                    runningConfig.startupParams['extractData']['matchScore'])

                if runningConfig.startupParams['storeData'][strategy]:
                    encodedContent = base64.b64encode(
                        pageSource.encode('utf-8'))
                    jsonResult[strategy]['objectResult'],  jsonResult[strategy]['objectTag'],  jsonResult[strategy]['objectId'] = save_object(
                        encodedContent, bucket, runningConfig, metadata, 'application/octet-stream')
                    jsonResult[strategy]['bucket'] = bucket

                if not screenshotSaved and (runningConfig.startupParams['storeData']['screenShot'] in ['onSelenium', 'always']):
                    # S = lambda X: runningConfig.driver.execute_script('return document.body.parentNode.scroll'+X)
                    # runningConfig.driver.set_window_size(S('Width'),S('Height')) # May need manual adjustment
                    # screenshotBase64 = runningConfig.driver.get_screenshot_as_base64()
                    screenshotBinary = localDriver.get_screenshot_as_png()
                    jsonResult['screenShotResult'], jsonResult['screenShotId'], dummy = save_object(
                        screenshotBinary, 'screenshot', runningConfig, metadata, 'image/png')
                    screenshotSaved = True
                close_driver(localDriver)    

            if strategy == 'walkDomTree':  # WALKDOMTREE ##############################################
                if (runningConfig.verbose):
                    print("Doing strategy", strategy)

                strategyFound = True
                # no errors, but empty list... we have to do the hard work
                if not seleniumLoaded:
                    localDriver.get(schemaUrl)
                    seleniumLoaded = True

                jsonResult[strategy]['realUrl'] = str(
                    localDriver.current_url)
                jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'] = dom_walk_extract(localDriver,
                                                                                                                                                           runningConfig.startupParams['extractData'][
                                                                                                                                                               'tags'], runningConfig.startupParams['extractData']['matchMethod'],
                                                                                                                                                           runningConfig.startupParams['extractData']['matchScore'])
                if not screenshotSaved and (runningConfig.startupParams['storeData']['screenShot'] in ['onSelenium', 'always']):
                  
                    screenshotBinary = localDriver.get_screenshot_as_png()
                    jsonResult['screenShotResult'], jsonResult['screenShotId'], dummy = save_object(
                        screenshotBinary, 'screenshot', runningConfig, metadata, 'image/png')
                    screenshotSaved = True

            # needed a check for unknown strategies placed in YAML file ######################################################################################
            if not strategyFound:
                jsonResult['result'] = C.ERR_UNKNOWN_STRATEGY
                jsonResult['processingTime'] = datetime.now() - \
                    jsonResult['processingTime']
                return jsonResult

            jsonResult[strategy]['strategyTimer'] = round(
                time.process_time() - jsonResult[strategy]['strategyTimer'], 2)

            if jsonResult[strategy]['strategyResult'] in [C.RES_WITH_TAG, C.ERR_WITH_IMGALT]:
                # strategy has been successful, break loop if we have results
                if len(jsonResult['tagsExtracted']):
                    # found something, we are happy with it, break loop
                    jsonResult['tagsFound'] = len(jsonResult['tagsExtracted'])
                    jsonResult['result'] = C.RES_WITH_TAG
                    jsonResult['winningStrategy'] = strategy
                    normalizedUrls = []
                    if runningConfig.verbose:
                        for tagFound in jsonResult['tagsExtracted']:
                            print("  %s tag: %s" % (strategy, tagFound))
                    for href in jsonResult['tagsExtracted']:
                        # verify that is an absolute path - sometimes urls are relatives and we need to add the host part
                        # needs to be improved, sometimes hosts and host/URL are summed, check if the url is http-starting
                        normalizedUrls.append(normalize_url(
                            jsonResult[strategy]['realUrl'], href))
                    jsonResult['tagsExtracted'] = normalizedUrls
                    jsonResult['processingTime'] = datetime.now() - \
                        jsonResult['processingTime']
                    return jsonResult
                else:
                    # no tags found, continue looping
                    if runningConfig.verbose:
                        print("No tag found with %s strategy" % (strategy))
            # loop has ended regularly. Bad news, we haven't found anything..
        if not screenshotSaved and runningConfig.startupParams['storeData']['screenShot'] in ['onFailure', 'always']:
            if not seleniumLoaded:
                localDriver.get(schemaUrl)
                seleniumLoaded = True
            screenshotBinary = localDriver.get_screenshot_as_png()
            jsonResult['screenShotResult'], jsonResult['screenShotId'], dummy = save_object(
                screenshotBinary, 'screenshot', runningConfig, metadata, 'image/png')
            screenshotSaved = True
        jsonResult['result'] = C.ERR_WITHOUT_TAG
        jsonResult['processingTime'] = datetime.now() - \
            jsonResult['processingTime']
        return jsonResult
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - process_url error is: ",
              type(e).__name__, "**", str(e))
        if type(e).__name__ == 'TimeoutException' or type(e).__name__ == 'ReadTimeout':
            jsonResult['result'] = C.ERR_TIMEOUT_URL
        elif type(e).__name__ == 'ConnectionError':
            jsonResult['result'] = C.ERR_CONNECTERROR_URL
        else:
            jsonResult['result'] = C.ERR_PROCESS_URL
        jsonResult['processingTime'] = datetime.now() - \
            jsonResult['processingTime']
        return jsonResult
    finally:
        close_driver(localDriver)
####################################################

####################################################
def check_url_(url):
    # Validate URL with schema
    urlPattern = "^https?:\\/\\/(?:www\\.)?[-a-zA-Z0-9@:%._\\+~#=]{1,256}\\.[a-zA-Z0-9()]{1,6}\\b(?:[-a-zA-Z0-9()@:%_\\+.~#?&\\/=]*)$"
    if re.match(urlPattern, url):
        return url
    else:
        urlPatternWithoutSchema = "^[-a-zA-Z0-9@:%._\\+~#=]{1,256}\\.[a-zA-Z0-9()]{1,6}\\b(?:[-a-zA-Z0-9()@:%_\\+.~#?&\\/=]*)$"
        if re.match(urlPatternWithoutSchema, url):
            return url
        else:
            return None
####################################################


####################################################
def check_url(url):
    # check if the url syntax is ok. Something like
    if validators.url(url, simple_host=True):
        return url
    else:
        return None
####################################################


####################################################
def driver_set_options(runningConfig):
    # permitted log levels: ALL, DEBUG, INFO, WARNING, SEVERE, and OFF   https://www.selenium.dev/documentation/webdriver/drivers/service/
    # permitted strategies: eager, normal, none   https://www.selenium.dev/documentation/webdriver/drivers/options/
    # headless: True | False
    # log_path: string
    # port: integer
    driver = None
    try:
        param_log_level = '--log-level=' + \
            runningConfig.startupParams['webdriver']['logLevel']
        options = Options()

        if (runningConfig.startupParams['server']['docker']):
            options.add_argument('--no-sandbox')
            options.add_argument('--ignore-certificate-errors')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-extensions')
            options.add_argument('--disable-gpu')
            options.add_argument('--remote-debugging-pipe')
        else:
            print("Running in terminal mode")

        options.accept_insecure_certs = True
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-infobars")
        options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

        prefs = C.CHROMEHEADERS

        # add prefs
        options.add_experimental_option("prefs", prefs)
        # options.set_preferences("general.useragent.override", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36")
        capabilities = DesiredCapabilities.CHROME.copy()
        capabilities['acceptSslCerts'] = True
        capabilities['acceptInsecureCerts'] = True
        options.page_load_strategy = runningConfig.startupParams['webdriver']['strategy']
        service = webdriver.chrome.service.Service(service_args=[param_log_level],
                                                   log_path=runningConfig.startupParams['webdriver']['logPath'],
                                                   desired_capabilities=capabilities)
        service.port = runningConfig.startupParams['webdriver']['basePort']
        driver = webdriver.Remote(command_executor=runningConfig.startupParams['webdriver']['remoteHost'],options=options)
        if (driver is None):
            raise Exception("Unable to start webdriver")
        driver.set_window_size(
            runningConfig.startupParams['crawler']['width'], runningConfig.startupParams['crawler']['height'])
        driver.set_page_load_timeout(
            runningConfig.startupParams['webdriver']['loadTimeout'])
        driver.set_script_timeout(
            runningConfig.startupParams['webdriver']['loadTimeout'])
        driver.implicitly_wait(
            runningConfig.startupParams['webdriver']['implicitWait'])

    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - driver_set_options error is: ",
              type(e).__name__, str(e))
        driver = None
    finally:
        return driver
####################################################

####################################################
def close_driver(driver):
    if driver is not None:
        try:
            driver.quit()
        except Exception:
            pass
    return C.RES_OK
####################################################


####################################################
def init_system(runningConfig):
    try:
        if platform.system() == 'Linux':
            # needed on ubuntu, OpenSSL default SECLEVEL is 2 and some sites are not compliant due to weak DH keys (es. www.cnr.it)
            requests.packages.urllib3.util.ssl_.DEFAULT_CIPHERS += '@SECLEVEL=1'
        urllib3.disable_warnings()
        #driver = driver_set_options(runningConfig)
        #driver.set_window_size(
        #    runningConfig.startupParams['crawler']['width'], runningConfig.startupParams['crawler']['height'])
        #if driver:
        #    runningConfig.driver = driver
        #else:
        #    raise Exception("Unable to start webdriver")

        # object store setup
        if runningConfig.startupParams['objectStore']['type'] == 'minio':
            # minio objectstore setup
            runningConfig.objectStore = Minio(
                runningConfig.startupParams['objectStore']['host'],
                runningConfig.startupParams['objectStore']['accessKey'],
                runningConfig.startupParams['objectStore']['secretKey'],
                secure=False
            )
    except Exception as e:
        print("init_system error: ", e)
        runningConfig.objectStore = None
        return C.ERR_INIT_SYSTEM
    finally:
        return C.RES_OK
####################################################


####################################################
def halt_system(runningConfig):
    if runningConfig.driver is not None:
        runningConfig.driver.close()
        runningConfig.driver.quit()
    return C.RES_OK
####################################################


####################################################
def my_pprint(var):
    obj_vars = vars(var)
    pprint(obj_vars)
    return C.RES_OK
####################################################
