##
#
#  release notes 3.1.3:
#  - matching now recognizes "trasparenza amministrativa" as alias of "amministrazione trasparente"
#  - page matching now also inspects normalized URL tokens
#
#  release notes 3.1.4:
#  - link matching now inspects short parent contexts and ranks transparency URLs first
#
#  release notes 3.1.5:
#  - transparency pages fall back to Selenium when HTTP preflight is reset
#
#  release notes 3.1.6:
#  - preflight fallback decision is traced for easier deployment checks
#
#  release notes 3.1.7:
#  - transparency https URLs also try http and may be served by preflight when browser is reset
#
#  release notes 3.1.8:
#  - Halley transparency URLs also try the no-www host alias before Selenium
#
#  release notes 3.1.9:
#  - requests and Chrome use the same configured user agent
#
#  release notes 3.2.0:
#  - transparency URL detection also handles concatenated path tokens
#  - matching normalizes accents
#
#  release notes 3.2.1:
#  - Hypersic transparency document pages are retried when they redirect to errore.aspx
#
#  release notes 3.2.2:
#  - Hypersic errore.aspx preflight responses are not returned as valid HTML
#
#  release notes 3.2.3:
#  - link ranking prefers URLs that contain the significant requested tag tokens
#
#  release notes 3.2.4:
#  - returned HTML expands ambiguous "Pagamenti" labels for pagamenti-dell-amministrazione links
#
#  release notes 3.1.2:
#  - htmlSource now tries https:// before http:// when schema is missing
#
#  release notes 3.1.1:
#  - selenium strategies now inspect iframe/frame content
#  - html preflight now forces selenium when iframe/frame tags are present
#  - meta refresh wait now uses webdriver.sleep instead of implicitWait
#  - get_page htmlSource now embeds iframe/frame HTML into returned htmlPage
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
import logging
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
from urllib.parse import urljoin, unquote
from minio import Minio
from minio.error import S3Error
import uuid
import base64
import html
import unicodedata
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
    string = unicodedata.normalize('NFKD', str(string or ''))
    string = ''.join([char for char in string if not unicodedata.combining(char)])
    string = string.lower()
    return " ".join(string.split())
####################################################


####################################################
def normalize_matching_aliases(string):
    normalized = normalize_string(string)
    aliasGroups = [
        ('amministrazione trasparente', 'trasparenza amministrativa'),
        ('societa trasparente', 'trasparenza societaria'),
        ('società trasparente', 'trasparenza societaria')
    ]
    for canonicalValue, aliasValue in aliasGroups:
        normalized = normalized.replace(aliasValue, canonicalValue)
    return normalized
####################################################


####################################################
def normalize_url_for_matching(url):
    try:
        decodedUrl = unquote(url or '')
        normalizedUrl = re.sub(r'https?://', ' ', decodedUrl, flags=re.IGNORECASE)
        normalizedUrl = re.sub(r'[^a-zA-Z0-9]+', ' ', normalizedUrl)
        return normalize_matching_aliases(normalizedUrl)
    except Exception:
        return ''
####################################################


####################################################
def string_match(str1, str2, method):
    normalizedStr1 = normalize_matching_aliases(str1)
    normalizedStr2 = normalize_matching_aliases(str2)
    if method == 'exactCaseInsensitive':
        if (normalizedStr1 == normalizedStr2):
            return 1.0
        else:
            return 0.0
    if method == 'simpleRatio':
        score = int(fuzzy.ratio(normalizedStr1, normalizedStr2)) / 100
        return score
    elif method == 'partialRatio':
        score = int(fuzzy.partial_ratio(normalizedStr1, normalizedStr2)) / 100
        return score
    elif method == 'tokenSortRatio':
        score = int(fuzzy.token_sort_ratio(normalizedStr1, normalizedStr2)) / 100
        return score
    elif method == 'tokenSetRatio':
        score = int(fuzzy.token_set_ratio(normalizedStr1, normalizedStr2)) / 100
        return score
    return 0.0

####################################################


####################################################
def extract_text_from_html_fragment(fragment):
    try:
        if fragment is None:
            return ''
        decodedFragment = html.unescape(str(fragment))
        soup = BeautifulSoup(decodedFragment, "html.parser")
        return normalize_string(soup.get_text(" ", strip=True))
    except Exception:
        return normalize_string(str(fragment or ''))
####################################################


####################################################
def get_bs_tag_match_candidates(tag):
    candidates = []
    try:
        directText = normalize_string(tag.get_text(" ", strip=True))
        if directText:
            candidates.append(directText)
    except Exception:
        pass

    for attributeName in ['title', 'aria-label', 'alt', 'value', 'data-title']:
        try:
            attributeValue = normalize_string(tag.get(attributeName) or '')
            if attributeValue and attributeValue not in candidates:
                candidates.append(attributeValue)
        except Exception:
            continue

    try:
        innerHtmlText = extract_text_from_html_fragment(tag.decode_contents())
        if innerHtmlText and innerHtmlText not in candidates:
            candidates.append(innerHtmlText)
    except Exception:
        pass

    return candidates
####################################################


####################################################
def get_bs_tag_context_match_candidates(tag, maxParentLevels=2, maxTextLength=300):
    candidates = get_bs_tag_match_candidates(tag)
    try:
        directText = normalize_string(tag.get_text(" ", strip=True))
        genericLinkTexts = [
            'leggi di più',
            'leggi di piu',
            'scopri di più',
            'scopri di piu',
            'maggiori informazioni',
            'dettagli',
            'vai',
            'accedi'
        ]
        if directText not in genericLinkTexts or get_url_match_priority(tag.get('href')) <= 0:
            return candidates
        parent = tag
        for _ in range(maxParentLevels):
            parent = parent.parent if parent else None
            if parent is None:
                break
            parentText = normalize_string(parent.get_text(" ", strip=True))
            if parentText and len(parentText) <= maxTextLength and parentText not in candidates:
                candidates.append(parentText)
    except Exception:
        pass
    return candidates
####################################################


####################################################
def get_url_match_priority(href):
    try:
        normalizedUrl = normalize_url_for_matching(href)
        priority = 0.0
        if 'amministrazione trasparente' in normalizedUrl:
            priority += 0.25
        if re.search(r'\btrasparenza\b', normalizedUrl):
            priority += 0.20
        if re.search(r'\btransparent\b|\btrasparente\b', normalizedUrl):
            priority += 0.10
        if re.search(r'\btopics?\b|\bargomenti?\b|\bmenu\b', normalizedUrl):
            priority -= 0.10
        return priority
    except Exception:
        return 0.0
####################################################


####################################################
def get_significant_match_tokens(text):
    normalizedText = normalize_matching_aliases(text)
    stopWords = {
        'a',
        'ad',
        'al',
        'alla',
        'all',
        'con',
        'da',
        'dal',
        'dalla',
        'de',
        'dei',
        'del',
        'dell',
        'della',
        'delle',
        'di',
        'e',
        'ed',
        'gli',
        'i',
        'il',
        'in',
        'la',
        'le',
        'lo',
        'per',
        'un',
        'una'
    }
    return [
        token
        for token in re.findall(r'[a-z0-9]+', normalizedText)
        if len(token) >= 4 and token not in stopWords
    ]
####################################################


####################################################
def get_url_tag_match_priority(href, tag):
    try:
        normalizedUrl = normalize_url_for_matching(href)
        normalizedTag = normalize_matching_aliases(tag)
        if not normalizedUrl or not normalizedTag:
            return 0.0

        priority = 0.0
        if normalizedTag in normalizedUrl:
            priority += 0.30

        tagTokens = get_significant_match_tokens(normalizedTag)
        if len(tagTokens) > 1:
            urlTokens = set(get_significant_match_tokens(normalizedUrl))
            matchedTokens = [token for token in tagTokens if token in urlTokens]
            priority += 0.20 * (len(matchedTokens) / len(tagTokens))
            if len(matchedTokens) < len(tagTokens):
                priority -= 0.05
        return priority
    except Exception:
        return 0.0
####################################################


####################################################
def append_ranked_href_candidate(candidates, href, score, label, tag=None):
    if not href:
        return
    rankScore = score + get_url_match_priority(href) + get_url_tag_match_priority(href, tag)
    for candidate in candidates:
        if candidate['href'] == href:
            if rankScore > candidate['rankScore']:
                candidate['score'] = score
                candidate['label'] = label
                candidate['rankScore'] = rankScore
            return
    candidates.append({
        'href': href,
        'score': score,
        'label': label,
        'rankScore': rankScore
    })
####################################################


####################################################
def is_relevant_match_for_tag(candidateText, tag, href):
    try:
        normalizedTag = normalize_matching_aliases(tag)
        normalizedCandidate = normalize_matching_aliases(candidateText)
        normalizedHref = normalize_url_for_matching(href)
        combinedText = normalizedCandidate + " " + normalizedHref
        if 'amministrazione trasparente' in normalizedTag:
            return re.search(r'\btrasparenza\b|\btrasparente\b|\btransparent\b', combinedText) is not None
        if 'societa trasparente' in normalizedTag or 'società trasparente' in normalizedTag:
            return re.search(r'\bsocieta\b|\bsocietà\b|\btrasparenza\b|\btrasparente\b|\btransparent\b', combinedText) is not None
        return True
    except Exception:
        return True
####################################################


####################################################
def ranked_candidates_to_result(candidates):
    sortedCandidates = sorted(candidates, key=lambda candidate: candidate['rankScore'], reverse=True)
    hrefTags = [candidate['href'] for candidate in sortedCandidates]
    hrefScores = [candidate['score'] for candidate in sortedCandidates]
    hrefLabels = [candidate['label'] for candidate in sortedCandidates]
    return hrefTags, hrefScores, hrefLabels
####################################################


####################################################
def expand_ambiguous_transparency_link_labels(content):
    try:
        if isinstance(content, bytes):
            contentText = content.decode('utf-8', errors='ignore')
            returnBytes = True
        else:
            contentText = str(content or '')
            returnBytes = False

        if 'pagamenti-dell-amministrazione' not in contentText:
            return content

        soup = BeautifulSoup(contentText, "html.parser")
        changed = False
        for anchor in soup.find_all('a', href=True):
            href = normalize_url_for_matching(anchor.get('href'))
            text = normalize_string(anchor.get_text(" ", strip=True))
            if 'pagamenti dell amministrazione' in href and text == 'pagamenti':
                anchor.string = "Pagamenti dell'amministrazione"
                anchor['title'] = "Pagamenti dell'amministrazione"
                anchor['aria-label'] = "Pagamenti dell'amministrazione"
                changed = True

        if not changed:
            return content

        expandedContent = str(soup)
        if returnBytes:
            return expandedContent.encode('utf-8')
        return expandedContent
    except Exception:
        return content
####################################################


####################################################
def get_web_element_match_candidates(element):
    candidates = []
    try:
        elementText = normalize_string(element.text or '')
        if elementText:
            candidates.append(elementText)
    except Exception:
        pass

    for attributeName in ['title', 'aria-label', 'alt', 'value', 'data-title']:
        try:
            attributeValue = normalize_string(element.get_attribute(attributeName) or '')
            if attributeValue and attributeValue not in candidates:
                candidates.append(attributeValue)
        except Exception:
            continue

    try:
        innerHtmlText = extract_text_from_html_fragment(element.get_attribute('innerHTML'))
        if innerHtmlText and innerHtmlText not in candidates:
            candidates.append(innerHtmlText)
    except Exception:
        pass

    return candidates
####################################################


####################################################
def get_web_element_context_match_candidates(element, maxParentLevels=2, maxTextLength=300):
    candidates = get_web_element_match_candidates(element)
    try:
        directText = normalize_string(element.text or '')
        genericLinkTexts = [
            'leggi di più',
            'leggi di piu',
            'scopri di più',
            'scopri di piu',
            'maggiori informazioni',
            'dettagli',
            'vai',
            'accedi'
        ]
        if directText not in genericLinkTexts or get_url_match_priority(element.get_attribute('href')) <= 0:
            return candidates
        parent = element
        for _ in range(maxParentLevels):
            parent = parent.find_element(By.XPATH, "./..")
            parentText = normalize_string(parent.text or '')
            if parentText and len(parentText) <= maxTextLength and parentText not in candidates:
                candidates.append(parentText)
    except Exception:
        pass
    return candidates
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
        hrefCandidates = []
        soup = BeautifulSoup(content, "html.parser")
        aTags = soup.find_all('a')

        # print("atags",aTags)
        for aTag in aTags:
            candidateTexts = get_bs_tag_context_match_candidates(aTag)
            for tag in tags:
                score = 0.0
                matchedLabel = ''
                for candidateText in candidateTexts:
                    candidateScore = string_match(candidateText, tag, fuzzyMethod)
                    if candidateScore > score and is_relevant_match_for_tag(candidateText, tag, aTag.get('href')):
                        score = candidateScore
                        matchedLabel = candidateText

                if score >= fuzzyMinimumScore:
                    # tag found, append to results - sometimes href is null, check before append
                    if aTag.get('href'):
                        append_ranked_href_candidate(
                            hrefCandidates,
                            aTag.get('href'),
                            score,
                            tag+"/"+matchedLabel,
                            tag)
        hrefTags, hrefScores, hrefLabels = ranked_candidates_to_result(hrefCandidates)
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
def beautiful_soup_extract_page_match(content, realUrl, tags, fuzzyMethod, fuzzyMinimumScore):
    try:
        hrefTags = []
        hrefScores = []
        hrefLabels = []
        soup = BeautifulSoup(content, "html.parser")
        pageTitle = soup.title.get_text(" ", strip=True) if soup.title else ""
        pageText = normalize_string(soup.get_text(" ", strip=True))
        pageUrl = normalize_url_for_matching(realUrl)

        for tag in tags:
            candidates = [pageTitle, pageText, pageUrl]
            bestScore = 0.0
            for candidate in candidates:
                if candidate:
                    score = string_match(candidate, tag, fuzzyMethod)
                    if score > bestScore:
                        bestScore = score
            if bestScore >= fuzzyMinimumScore:
                hrefTags.append(realUrl)
                hrefScores.append(bestScore)
                hrefLabels.append(tag+"/PAGE")

        if len(hrefTags):
            return C.RES_WITH_TAG, hrefTags, hrefScores, hrefLabels
        return C.ERR_WITHOUT_TAG, hrefTags, hrefScores, hrefLabels
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - beautiful_soup_extract_page_match error is: ",
              type(e).__name__, str(e))
        return C.ERR_BS_EXTRACT, [], [], []
####################################################


####################################################
def count_frame_tags(content):
    try:
        soup = BeautifulSoup(content, "html.parser")
        return len(soup.find_all(['iframe', 'frame']))
    except Exception:
        return 0
####################################################


####################################################
def with_temporary_implicit_wait(driver, waitSeconds, callback, restoreWaitSeconds=120):
    try:
        driver.implicitly_wait(waitSeconds)
        return callback()
    finally:
        driver.implicitly_wait(restoreWaitSeconds)
####################################################


####################################################
def get_configured_implicit_wait(runningConfig, defaultValue=120):
    try:
        return runningConfig.startupParams['webdriver'].get('implicitWait', defaultValue)
    except Exception:
        return defaultValue
####################################################


####################################################
def dom_walk_extract(driver, tags, fuzzyMethod, fuzzyMinimumScore):
    try:
        # parse the stream, search for a case insensitive matching of tag, append all occurrences to the return value
        hrefTags = []
        hrefScores = []
        hrefLabels = []
        hrefCandidates = []

        # findList = driver.find_elements( By.XPATH, "//*"  )    oppure "//img[@alt!='']"
        findList = driver.find_elements(By.XPATH, "//a[@href!='']")
        for element in findList:
            candidateTexts = get_web_element_context_match_candidates(element)
            if candidateTexts:
                for tag in tags:
                    score = 0.0
                    matchedLabel = ''
                    for candidateText in candidateTexts:
                        candidateScore = string_match(candidateText, tag, fuzzyMethod)
                        if candidateScore > score and is_relevant_match_for_tag(candidateText, tag, element.get_attribute('href')):
                            score = candidateScore
                            matchedLabel = candidateText
                    if score >= fuzzyMinimumScore:
                        if (element.is_enabled()):
                            if (element.get_attribute('href')):
                                append_ranked_href_candidate(
                                    hrefCandidates,
                                    element.get_attribute('href'),
                                    score,
                                    tag+"/"+matchedLabel,
                                    tag)
            else:
                inner = element.get_attribute('innerHTML')
                for tag in tags:
                    result, dummyTags, score = beautiful_soup_extract_img(
                        inner, tag, fuzzyMethod, fuzzyMinimumScore)
                    if (result == C.RES_WITH_TAG):
                        hrefTags.append(element.get_attribute('href'))
                        hrefScores = score
                        hrefLabels.append(tag+"/"+tag)
                        return C.ERR_WITH_IMGALT, hrefTags, hrefScores, hrefLabels
        hrefTags, hrefScores, hrefLabels = ranked_candidates_to_result(hrefCandidates)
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
def extract_from_frames(driver, tags, fuzzyMethod, fuzzyMinimumScore, mode, implicitWaitSeconds=120):
    try:
        frameSelector = "//iframe | //frame"
        frameList = with_temporary_implicit_wait(
            driver,
            0,
            lambda: driver.find_elements(By.XPATH, frameSelector),
            implicitWaitSeconds
        )
        for index in range(len(frameList)):
            try:
                driver.switch_to.default_content()
                frameList = with_temporary_implicit_wait(
                    driver,
                    0,
                    lambda: driver.find_elements(By.XPATH, frameSelector),
                    implicitWaitSeconds
                )
                if index >= len(frameList):
                    break

                frameElement = frameList[index]
                frameBaseUrl = frameElement.get_attribute('src') or driver.current_url
                driver.switch_to.frame(frameElement)

                if mode == 'htmlSource':
                    frameSource = driver.find_element(
                        By.XPATH, "//*").get_attribute("outerHTML")
                    result, hrefTags, hrefScores, hrefLabels = beautiful_soup_extract(
                        frameSource, tags, fuzzyMethod, fuzzyMinimumScore)
                    if result == C.ERR_WITHOUT_TAG:
                        result, hrefTags, hrefScores, hrefLabels = beautiful_soup_extract_page_match(
                            frameSource, frameBaseUrl, tags, fuzzyMethod, fuzzyMinimumScore)
                else:
                    result, hrefTags, hrefScores, hrefLabels = dom_walk_extract(
                        driver, tags, fuzzyMethod, fuzzyMinimumScore)

                if result in [C.RES_WITH_TAG, C.ERR_WITH_IMGALT] and len(hrefTags):
                    hrefLabels = ["IFRAME/" + str(label) for label in hrefLabels]
                    return result, hrefTags, hrefScores, hrefLabels, frameBaseUrl
            except Exception as e:
                continue
            finally:
                driver.switch_to.default_content()
        return C.ERR_WITHOUT_TAG, [], [], [], None
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        print("ErrorStack - exception type: ", exception_type)
        print("ErrorStack - File name: ", filename)
        print("ErrorStack - Line number: ", line_number)
        print("ErrorStack - extract_from_frames error is: ",
              type(e).__name__, str(e))
        return C.ERR_DOMWALK_EXTRACT, [], [], [], None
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
    # Use the standard URL resolver instead of manual string concatenation.
    # This correctly handles relative links to files such as PDFs.
    return urljoin(realUrl, href)
####################################################


####################################################
def save_screenshot():
    return C.RES_OK
####################################################


####################################################
def is_pdf_resource(url, contentType=None):
    try:
        normalizedUrl = (url or '').split('?', 1)[0].split('#', 1)[0].lower()
        normalizedContentType = (contentType or '').lower()
        return normalizedUrl.endswith('.pdf') or 'application/pdf' in normalizedContentType
    except Exception:
        return False
####################################################


####################################################
def analyze_browser_rendering_signals(content, contentType=None):
    try:
        normalizedContentType = (contentType or '').lower()
        if normalizedContentType and 'text/html' not in normalizedContentType:
            return {
                'requiresBrowser': True,
                'score': 100,
                'reasons': ['non_html_content_type']
            }

        if isinstance(content, bytes):
            html = content.decode('utf-8', errors='ignore')
        else:
            html = str(content)

        htmlLower = html.lower()
        textOnly = re.sub(r'<[^>]+>', ' ', htmlLower)
        textOnly = re.sub(r'\s+', ' ', textOnly).strip()

        anchorCount = len(re.findall(r'<a\b[^>]*href=', htmlLower))
        scriptSrcs = re.findall(r'<script\b[^>]*src=["\']([^"\']+)["\']', htmlLower)
        scriptCount = len(re.findall(r'<script\b', htmlLower))
        customElementCount = len(re.findall(r'<[a-z]+-[a-z0-9-]+\b', htmlLower))
        placeholderPatterns = [
            'wait-container',
            'loading',
            'spinner',
            'skeleton',
            'cookieconsent',
            'consenso cookie'
        ]
        bundlePatterns = [
            '/build.js',
            '/main.js',
            '/app.js',
            '/bundle.js',
            'runtime.',
            'chunk.',
            'webpack'
        ]
        appRootPatterns = [
            '<iframe',
            '<frame',
            'http-equiv="refresh"',
            "http-equiv='refresh'",
            '__next',
            'id="app"',
            "id='app'",
            'id="root"',
            "id='root'",
            'ng-app',
            'data-reactroot',
            '<myp-application',
            'myportal-content'
        ]

        score = 0
        reasons = []

        if any(pattern in htmlLower for pattern in appRootPatterns):
            score += 4
            reasons.append('known_app_root_or_refresh')

        if customElementCount >= 3:
            score += 2
            reasons.append('many_custom_elements')
        elif customElementCount >= 1:
            score += 1
            reasons.append('custom_elements_present')

        if any(pattern in htmlLower for pattern in placeholderPatterns):
            score += 2
            reasons.append('placeholder_or_loading_markup')

        if any(pattern in htmlLower for pattern in bundlePatterns):
            score += 2
            reasons.append('frontend_bundle_detected')

        if scriptCount >= 8:
            score += 2
            reasons.append('script_heavy_document')
        elif scriptCount >= 4:
            score += 1
            reasons.append('multiple_scripts')

        if anchorCount == 0 and scriptCount >= 1:
            score += 4
            reasons.append('no_links_in_initial_dom')
        elif anchorCount < 3 and scriptCount >= 3:
            score += 2
            reasons.append('very_few_links_in_initial_dom')
        elif anchorCount < 10 and scriptCount > anchorCount:
            score += 1
            reasons.append('scripts_outnumber_links')

        if len(textOnly) >= 1000 and anchorCount == 0:
            score += 2
            reasons.append('text_heavy_but_not_navigable')

        if '<html' in htmlLower and '<body' in htmlLower and anchorCount >= 10 and len(textOnly) >= 1000 and score < 3:
            return {
                'requiresBrowser': False,
                'score': score,
                'reasons': reasons or ['substantial_static_html']
            }

        return {
            'requiresBrowser': score >= 4,
            'score': score,
            'reasons': reasons
        }
    except Exception:
        return {
            'requiresBrowser': True,
            'score': 100,
            'reasons': ['analysis_exception']
        }
####################################################


####################################################
def requires_browser_rendering(content, contentType=None):
    return analyze_browser_rendering_signals(content, contentType)['requiresBrowser']
####################################################


####################################################
def is_error_response_status(statusCode):
    try:
        return statusCode is not None and int(statusCode) >= 400
    except Exception:
        return False
####################################################


####################################################
def is_blocked_or_error_html(content):
    try:
        if isinstance(content, bytes):
            html = content.decode('utf-8', errors='ignore')
        else:
            html = str(content)

        normalizedHtml = re.sub(r'\s+', ' ', html.lower()).strip()
        blockedPatterns = [
            'the request is blocked',
            '<title>service unavailable</title>',
            '<h1>access denied</h1>',
            '<title>access denied</title>',
            '<title>request blocked</title>',
            'request blocked'
        ]
        return any(pattern in normalizedHtml for pattern in blockedPatterns)
    except Exception:
        return False
####################################################


####################################################
def get_timeout_setting(runningConfig, key, defaultValue):
    try:
        return runningConfig.startupParams['webdriver'].get(key, defaultValue)
    except Exception:
        return defaultValue
####################################################


####################################################
def is_transparency_url(url):
    try:
        normalizedUrl = normalize_url_for_matching(url)
        compactUrl = re.sub(r'\s+', '', normalizedUrl)
        return re.search(r'\btrasparenza\b|\btrasparente\b|\btransparent\b', normalizedUrl) is not None or \
            'trasparenza' in compactUrl or 'trasparente' in compactUrl or 'transparent' in compactUrl
    except Exception:
        return False
####################################################


####################################################
def is_hypersic_transparency_docs_url(url):
    try:
        normalizedUrl = normalize_url_for_matching(url)
        return 'hypersicapp' in normalizedUrl and 'trasparenzaamministrativadocs' in re.sub(r'\s+', '', normalizedUrl)
    except Exception:
        return False
####################################################


####################################################
def is_hypersic_error_url(url):
    try:
        normalizedUrl = normalize_url_for_matching(url)
        return 'hypersicapp' in normalizedUrl and 'errore aspx' in normalizedUrl
    except Exception:
        return False
####################################################


####################################################
def append_unique_url_candidate(candidates, url):
    if url and url not in candidates:
        candidates.append(url)
####################################################


####################################################
def add_halley_no_www_aliases(candidates):
    try:
        expandedCandidates = []
        for candidate in candidates:
            append_unique_url_candidate(expandedCandidates, candidate)
            if re.match(r'https?:\/\/www\.halleyweb\.com\/', candidate or '', flags=re.IGNORECASE):
                append_unique_url_candidate(
                    expandedCandidates,
                    re.sub(r'^(https?:\/\/)www\.halleyweb\.com\/', r'\1halleyweb.com/', candidate, flags=re.IGNORECASE)
                )
        return expandedCandidates
    except Exception:
        return candidates
####################################################


####################################################
def build_requested_url_candidates(url):
    candidates = []
    if re.match(r'(http|https):\/\/', url or '') is not None:
        append_unique_url_candidate(candidates, url)
        if re.match(r'https:\/\/', url or '', flags=re.IGNORECASE) is not None and is_transparency_url(url):
            append_unique_url_candidate(candidates, re.sub(r'^https://', 'http://', url, flags=re.IGNORECASE))
        return add_halley_no_www_aliases(candidates)
    append_unique_url_candidate(candidates, "https://" + url)
    append_unique_url_candidate(candidates, "http://" + url)
    return add_halley_no_www_aliases(candidates)
####################################################


####################################################
def wait_after_meta_refresh(runningConfig, traceId=None):
    waitSeconds = get_timeout_setting(runningConfig, 'sleep', 0.5)
    if traceId is not None:
        trace_get_page(runningConfig, traceId, 'meta_refresh_wait', {
            'waitSeconds': waitSeconds
        })
    time.sleep(waitSeconds)
####################################################


####################################################
def probe_resource(url, headers, runningConfig):
    response = None
    try:
        timeout = (
            get_timeout_setting(runningConfig, 'preflightConnectTimeout', 5),
            get_timeout_setting(runningConfig, 'pdfProbeTimeout', 5)
        )
        response = requests.head(url, verify=False, headers=headers, timeout=timeout, allow_redirects=True)
        return response.url, response.headers.get('Content-Type')
    except Exception:
        return None, None
    finally:
        if response is not None:
            response.close()
####################################################


####################################################
def fetch_http_preflight(url, headers, runningConfig):
    response = None
    try:
        timeout = (
            get_timeout_setting(runningConfig, 'preflightConnectTimeout', 5),
            get_timeout_setting(runningConfig, 'preflightReadTimeout', 15)
        )
        maxAttempts = 6 if is_hypersic_transparency_docs_url(url) else 1
        lastResponse = None
        for attempt in range(maxAttempts):
            if response is not None:
                response.close()
            response = requests.get(url, verify=False, headers=headers, timeout=timeout, stream=True)
            lastResponse = response
            if not is_hypersic_error_url(response.url):
                break
            if attempt < maxAttempts - 1:
                time.sleep(0.2)

        response = lastResponse
        if is_hypersic_transparency_docs_url(url) and is_hypersic_error_url(response.url):
            raise Exception("Hypersic transparency document redirected to errore.aspx")
        realUrl = response.url
        contentType = response.headers.get('Content-Type')
        if is_pdf_resource(realUrl, contentType):
            return {
                'statusCode': response.status_code,
                'realUrl': realUrl,
                'contentType': contentType,
                'content': None,
                'isPdf': True
            }

        return {
            'statusCode': response.status_code,
            'realUrl': realUrl,
            'contentType': contentType,
            'content': response.content,
            'isPdf': False
        }
    finally:
        if response is not None:
            response.close()
####################################################


####################################################
def should_fallback_to_selenium_on_preflight_error(error, runningConfig, url=None):
    fallbackEnabled = bool(get_timeout_setting(runningConfig, 'fallbackToSeleniumOnPreflightError', False))
    errorType = type(error).__name__
    if errorType == 'ConnectionError' and is_transparency_url(url):
        return True
    if errorType in ['ReadTimeout', 'ConnectTimeout', 'ConnectionError']:
        return fallbackEnabled
    return True
####################################################


####################################################
def trace_get_page(runningConfig, traceId, phase, details=None):
    if details is None:
        details = {}
    detailsText = ", ".join([str(key) + "=" + str(value) for key, value in details.items()])
    logging.info("GET_PAGE_TRACE [%s] %s %s", traceId, phase, detailsText)
####################################################


####################################################
def get_page(url, method, saveObject, saveScreenshot, runningConfig):
    localDriver = None
    try:
        traceId = str(uuid.uuid4())[:8]
        startTime = datetime.now()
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
        trace_get_page(runningConfig, traceId, 'start', {'url': url, 'method': method})

        if method not in ['httpStream', 'htmlSource']:
            # check if method is known
            jsonResult['result'] = C.ERR_UNKNOWN_STRATEGY
            jsonResult['message'] = 'Unknown method: '+method
            trace_get_page(runningConfig, traceId, 'invalid_method', {'method': method})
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
                pageSource = expand_ambiguous_transparency_link_labels(pageSource)
                jsonResult['htmlPage'] = str(base64.b64encode(pageSource))
                jsonResult['result'] = C.RES_OK

            if method == 'htmlSource':
                # known method, let's check schema in url request and eventually add it
                candidateUrls = build_requested_url_candidates(jsonResult['requestedUrl'])
                jsonResult['requestedUrl'] = candidateUrls[0]

                if is_pdf_resource(jsonResult['requestedUrl']):
                    jsonResult['realUrl'] = jsonResult['requestedUrl']
                    jsonResult['result'] = C.ERR_WITHOUT_TAG
                    jsonResult['message'] = 'PDF resource skipped'
                    return jsonResult

                headers = C.HEADERS
                try:
                    lastPreflightError = None
                    request = None
                    for candidateUrl in candidateUrls:
                        jsonResult['requestedUrl'] = candidateUrl
                        probeStart = datetime.now()
                        probedUrl, probedContentType = probe_resource(jsonResult['requestedUrl'], headers, runningConfig)
                        trace_get_page(runningConfig, traceId, 'probe_done', {
                            'elapsedMs': int((datetime.now() - probeStart).total_seconds() * 1000),
                            'requestedUrl': jsonResult['requestedUrl'],
                            'probedUrl': probedUrl,
                            'contentType': probedContentType
                        })
                        if is_pdf_resource(probedUrl or jsonResult['requestedUrl'], probedContentType):
                            jsonResult['realUrl'] = probedUrl or jsonResult['requestedUrl']
                            jsonResult['result'] = C.ERR_WITHOUT_TAG
                            jsonResult['message'] = 'PDF resource skipped'
                            trace_get_page(runningConfig, traceId, 'pdf_skipped_probe', {'realUrl': jsonResult['realUrl']})
                            return jsonResult
                        try:
                            preflightStart = datetime.now()
                            request = fetch_http_preflight(jsonResult['requestedUrl'], headers, runningConfig)
                            trace_get_page(runningConfig, traceId, 'preflight_done', {
                                'elapsedMs': int((datetime.now() - preflightStart).total_seconds() * 1000),
                                'requestedUrl': jsonResult['requestedUrl'],
                                'statusCode': request['statusCode'],
                                'realUrl': request['realUrl'],
                                'contentType': request['contentType'],
                                'isPdf': request['isPdf'],
                                'contentLength': 0 if request['content'] is None else len(request['content'])
                            })
                            break
                        except Exception as preflightError:
                            lastPreflightError = preflightError
                            trace_get_page(runningConfig, traceId, 'preflight_candidate_failed', {
                                'requestedUrl': jsonResult['requestedUrl'],
                                'errorType': type(preflightError).__name__,
                                'error': str(preflightError)
                            })
                            request = None
                    if request is None and lastPreflightError is not None:
                        raise lastPreflightError
                    if request is None:
                        raise Exception("Unable to resolve requested URL")

                    if request['isPdf']:
                        jsonResult['realUrl'] = request['realUrl']
                        jsonResult['result'] = C.ERR_WITHOUT_TAG
                        jsonResult['message'] = 'PDF resource skipped'
                        trace_get_page(runningConfig, traceId, 'pdf_skipped_preflight', {'realUrl': jsonResult['realUrl']})
                        return jsonResult
                    if is_error_response_status(request['statusCode']) or is_blocked_or_error_html(request['content']):
                        trace_get_page(runningConfig, traceId, 'preflight_requires_selenium', {
                            'realUrl': request['realUrl'],
                            'statusCode': request['statusCode'],
                            'reason': 'error_or_blocked_preflight_response'
                        })
                    elif not requires_browser_rendering(request['content'], request['contentType']) or is_transparency_url(request['realUrl']):
                        jsonResult['realUrl'] = request['realUrl']
                        pageSource = expand_ambiguous_transparency_link_labels(request['content'])
                        jsonResult['htmlPage'] = str(base64.b64encode(pageSource))
                        jsonResult['length'] = len(jsonResult['htmlPage'])
                        jsonResult['result'] = C.RES_OK
                        trace_get_page(runningConfig, traceId, 'served_by_preflight', {
                            'realUrl': jsonResult['realUrl'],
                            'statusCode': request['statusCode'],
                            'length': jsonResult['length'],
                            'reason': 'static_html_or_transparency_url',
                            'elapsedMs': int((datetime.now() - startTime).total_seconds() * 1000)
                        })
                        if (runningConfig.verbose):
                            print("HTMLSource served by HTTP preflight: ", jsonResult['realUrl'])
                        return jsonResult
                    else:
                        trace_get_page(runningConfig, traceId, 'preflight_requires_selenium', {
                            'realUrl': request['realUrl'],
                            'statusCode': request['statusCode'],
                            'reason': 'dynamic_or_frame_content'
                        })
                except Exception as e:
                    shouldFallbackToSelenium = should_fallback_to_selenium_on_preflight_error(
                        e, runningConfig, jsonResult['requestedUrl'])
                    trace_get_page(runningConfig, traceId, 'preflight_error_decision', {
                        'requestedUrl': jsonResult['requestedUrl'],
                        'errorType': type(e).__name__,
                        'isTransparencyUrl': is_transparency_url(jsonResult['requestedUrl']),
                        'fallbackEnabled': get_timeout_setting(runningConfig, 'fallbackToSeleniumOnPreflightError', False),
                        'shouldFallbackToSelenium': shouldFallbackToSelenium
                    })
                    if not shouldFallbackToSelenium:
                        jsonResult['realUrl'] = jsonResult['requestedUrl']
                        if type(e).__name__ in ['ReadTimeout', 'ConnectTimeout']:
                            jsonResult['result'] = C.ERR_TIMEOUT_URL
                            jsonResult['message'] = 'HTTP preflight timeout'
                        elif type(e).__name__ == 'ConnectionError':
                            jsonResult['result'] = C.ERR_CONNECTERROR_URL
                            jsonResult['message'] = 'HTTP preflight connection error'
                        else:
                            jsonResult['result'] = C.ERR_PROCESS_URL
                            jsonResult['message'] = 'HTTP preflight error'
                        trace_get_page(runningConfig, traceId, 'preflight_failed_fast', {
                            'errorType': type(e).__name__,
                            'message': jsonResult['message'],
                            'elapsedMs': int((datetime.now() - startTime).total_seconds() * 1000)
                        })
                        return jsonResult
                    trace_get_page(runningConfig, traceId, 'preflight_fallback_selenium', {
                        'errorType': type(e).__name__,
                        'error': str(e)
                    })
                    if (runningConfig.verbose):
                        print("HTTP preflight failed, fallback to Selenium:", type(e).__name__, str(e))

                localDriver = driver_set_options(runningConfig)
                configuredImplicitWait = get_configured_implicit_wait(runningConfig)
                seleniumStart = datetime.now()
                print("HTMLSource requested URL: ", jsonResult['requestedUrl'])
                localDriver.get(jsonResult['requestedUrl'])
                trace_get_page(runningConfig, traceId, 'selenium_get_done', {
                    'elapsedMs': int((datetime.now() - seleniumStart).total_seconds() * 1000),
                    'requestedUrl': jsonResult['requestedUrl']
                })
                time.sleep(runningConfig.startupParams['webdriver']['pageLoadWait'])
                trace_get_page(runningConfig, traceId, 'selenium_wait_done', {
                    'waitSeconds': runningConfig.startupParams['webdriver']['pageLoadWait']
                })
                # looking for http-equiv="refresh" and waiting                
                pageSource = localDriver.page_source
                trace_get_page(runningConfig, traceId, 'selenium_page_source_loaded', {
                    'pageSourceLength': len(pageSource)
                })

                if re.search('http-equiv=[\"\']*refresh', pageSource):
                    wait_after_meta_refresh(runningConfig, traceId)
                    if (runningConfig.verbose):
                        print("Waiting",get_timeout_setting(runningConfig, 'sleep', 0.5),"seconds for refresh...")
                    trace_get_page(runningConfig, traceId, 'selenium_meta_refresh_done', {})
                jsonResult['realUrl'] = str(localDriver.current_url)
                trace_get_page(runningConfig, traceId, 'selenium_current_url_loaded', {
                    'realUrl': jsonResult['realUrl']
                })
                pageSource = localDriver.find_element(
                    By.XPATH, "//*").get_attribute("outerHTML")
                trace_get_page(runningConfig, traceId, 'selenium_outer_html_loaded', {
                    'outerHtmlLength': len(pageSource)
                })
                frameCount = count_frame_tags(pageSource)
                trace_get_page(runningConfig, traceId, 'selenium_frame_scan_done', {
                    'frameCount': frameCount
                })
                embeddedFrames = []
                if frameCount:
                    for index in range(frameCount):
                        try:
                            localDriver.switch_to.default_content()
                            frameList = with_temporary_implicit_wait(
                                localDriver,
                                0,
                                lambda: localDriver.find_elements(By.XPATH, "//iframe | //frame"),
                                configuredImplicitWait
                            )
                            if index >= len(frameList):
                                break
                            frameSrc = frameList[index].get_attribute('src') or jsonResult['realUrl']
                            localDriver.switch_to.frame(frameList[index])
                            frameOuterHtml = localDriver.find_element(
                                By.XPATH, "//*").get_attribute("outerHTML")
                            embeddedFrames.append(
                                '<div data-crawler-embedded-frame="true" data-frame-index="{0}" data-frame-src="{1}">{2}</div>'.format(
                                    index,
                                    frameSrc.replace('"', '&quot;'),
                                    frameOuterHtml
                                )
                            )
                        except Exception:
                            trace_get_page(runningConfig, traceId, 'selenium_frame_embed_failed', {
                                'frameIndex': index
                            })
                            continue
                        finally:
                            localDriver.switch_to.default_content()
                            localDriver.implicitly_wait(configuredImplicitWait)
                if embeddedFrames:
                    pageSource = pageSource + "<!-- CRAWLER_EMBEDDED_FRAMES_START -->" + \
                        "".join(embeddedFrames) + "<!-- CRAWLER_EMBEDDED_FRAMES_END -->"
                    trace_get_page(runningConfig, traceId, 'selenium_frames_embedded', {
                        'embeddedFrameCount': len(embeddedFrames),
                        'combinedHtmlLength': len(pageSource)
                    })
                pageSource = expand_ambiguous_transparency_link_labels(pageSource)
                jsonResult['htmlPage'] = str(
                    base64.b64encode(pageSource.encode('utf-8')))
                trace_get_page(runningConfig, traceId, 'selenium_html_encoded', {
                    'encodedLength': len(jsonResult['htmlPage'])
                })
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
            trace_get_page(runningConfig, traceId, 'return', {
                'result': jsonResult['result'],
                'realUrl': jsonResult['realUrl'],
                'length': jsonResult['length'],
                'elapsedMs': int((datetime.now() - startTime).total_seconds() * 1000)
            })
            return jsonResult
    except Exception as e:
        exception_type, exception_object, exception_traceback = sys.exc_info()
        filename = exception_traceback.tb_frame.f_code.co_filename
        line_number = exception_traceback.tb_lineno
        try:
            trace_get_page(runningConfig, traceId, 'exception', {
                'errorType': type(e).__name__,
                'error': str(e),
                'file': filename,
                'line': line_number
            })
        except Exception:
            pass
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
                if is_pdf_resource(jsonResult[strategy]['realUrl'], request.headers.get('Content-Type')):
                    jsonResult[strategy]['strategyResult'] = C.ERR_WITHOUT_TAG
                    jsonResult['result'] = C.ERR_WITHOUT_TAG
                    jsonResult['processingTime'] = datetime.now() - \
                        jsonResult['processingTime']
                    return jsonResult
                jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'] = beautiful_soup_extract(pageSource,
                                            runningConfig.startupParams['extractData']['tags'],
                                            runningConfig.startupParams['extractData']['matchMethod'],
                                            runningConfig.startupParams['extractData']['matchScore'])
                if jsonResult[strategy]['strategyResult'] == C.ERR_WITHOUT_TAG:
                    jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'] = beautiful_soup_extract_page_match(
                        pageSource,
                        jsonResult[strategy]['realUrl'],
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
                if is_pdf_resource(schemaUrl):
                    jsonResult[strategy]['strategyResult'] = C.ERR_WITHOUT_TAG
                    continue
                # no errors, but empty list... we have to ask to Selenium to save the world..
                localDriver = driver_set_options(runningConfig)
                localDriver.get(schemaUrl)
                # looking for http-equiv="refresh" and waiting
                pageSource = localDriver.page_source
                if re.search('http-equiv=[\"\']*refresh', pageSource):
                    wait_after_meta_refresh(runningConfig)
                    if (runningConfig.verbose):
                        print("Waiting",get_timeout_setting(runningConfig, 'sleep', 0.5),"seconds for refresh...")
                seleniumLoaded = True
                jsonResult[strategy]['realUrl'] = str(
                    localDriver.current_url)
                if is_pdf_resource(jsonResult[strategy]['realUrl']):
                    jsonResult[strategy]['strategyResult'] = C.ERR_WITHOUT_TAG
                    close_driver(localDriver)
                    localDriver = None
                    continue
                pageSource = localDriver.find_element(
                    By.XPATH, "//*").get_attribute("outerHTML")
                jsonResult[strategy]['strategyResult'], 
                jsonResult['tagsExtracted'], 
                jsonResult['tagsScores'], 
                jsonResult['tagsLabels'] = beautiful_soup_extract(pageSource,
                    runningConfig.startupParams['extractData'][
                        'tags'], runningConfig.startupParams['extractData']['matchMethod'],
                    runningConfig.startupParams['extractData']['matchScore'])
                if jsonResult[strategy]['strategyResult'] == C.ERR_WITHOUT_TAG:
                    jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'], frameBaseUrl = extract_from_frames(
                        localDriver,
                        runningConfig.startupParams['extractData']['tags'],
                        runningConfig.startupParams['extractData']['matchMethod'],
                        runningConfig.startupParams['extractData']['matchScore'],
                        'htmlSource',
                        get_configured_implicit_wait(runningConfig))
                    if frameBaseUrl is not None:
                        jsonResult[strategy]['realUrl'] = frameBaseUrl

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
                if is_pdf_resource(schemaUrl):
                    jsonResult[strategy]['strategyResult'] = C.ERR_WITHOUT_TAG
                    continue
                # no errors, but empty list... we have to do the hard work
                if not seleniumLoaded:
                    localDriver.get(schemaUrl)
                    seleniumLoaded = True

                jsonResult[strategy]['realUrl'] = str(
                    localDriver.current_url)
                if is_pdf_resource(jsonResult[strategy]['realUrl']):
                    jsonResult[strategy]['strategyResult'] = C.ERR_WITHOUT_TAG
                    continue
                jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'] = dom_walk_extract(localDriver,
                                                                                                                                                           runningConfig.startupParams['extractData'][
                                                                                                                                                               'tags'], runningConfig.startupParams['extractData']['matchMethod'],
                                                                                                                                                           runningConfig.startupParams['extractData']['matchScore'])
                if jsonResult[strategy]['strategyResult'] == C.ERR_WITHOUT_TAG:
                    jsonResult[strategy]['strategyResult'], jsonResult['tagsExtracted'], jsonResult['tagsScores'], jsonResult['tagsLabels'], frameBaseUrl = extract_from_frames(
                        localDriver,
                        runningConfig.startupParams['extractData']['tags'],
                        runningConfig.startupParams['extractData']['matchMethod'],
                        runningConfig.startupParams['extractData']['matchScore'],
                        'walkDomTree',
                        get_configured_implicit_wait(runningConfig))
                    if frameBaseUrl is not None:
                        jsonResult[strategy]['realUrl'] = frameBaseUrl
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
        userAgent = runningConfig.startupParams['webdriver'].get('userAgent', C.DEFAULT_USER_AGENT)
        options.add_argument("user-agent=" + userAgent)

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
