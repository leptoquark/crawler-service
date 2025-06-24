from fastapi import FastAPI
import os
import signal
import fastapi
from fastapi.responses import JSONResponse
from fastapi import FastAPI
from pydantic import BaseModel
from contextlib import asynccontextmanager
import logging
import crawlerLib as L
import crawlerConstants as C
import json
from typing import Optional
from pydantic import BaseModel, Field
import platform

####################################################
class crawlerRequest (BaseModel):
    url: str = Field(examples=["www.cnr.it"])
    crawlingMode: str = Field(examples=["httpStream", "htmlSource"])
    saveObject: bool | None = Field(default = False, examples=["False", "True"])
    saveScreenshot: Optional[bool] = False

    model_config = {
            "json_schema_extra": {
                "examples": [
                    {
                        "url": "www.cnr.it",
                        "crawlingMode": "httpStream",
                        "saveObject": False,
                        "saveScreenshot": False,
                    }
                ]
            }
        }
####################################################

####################################################
def json_serializer(obj):
    if isinstance(obj, bytes):
        return obj.decode('utf-8')
    return obj
####################################################


####################################################
def crawl_page(request: crawlerRequest):

    jsonResult = L.get_page(request.url, request.crawlingMode, request.saveObject, request.saveScreenshot, app.runningConfig)
    # print(jsonResult)
    jsonObject = json.dumps(json_serializer(jsonResult), indent = 4) 

    return fastapi.Response(status_code=200, content=jsonObject, media_type="application/json")
####################################################


####################################################
def inspect_home_page(domain: str):
    logging.info('Inspect...')
    jsonResult = L.process_url(domain,app.runningConfig)
    print (jsonResult)
    jsonObject = json.dumps(jsonResult, indent = 4) 
    if app.runningConfig.verbose:
        logging.info(L.format_result(jsonResult, app.runningConfig))
    return fastapi.Response(status_code=200, content=jsonObject, media_type="application/json")
####################################################


####################################################
def shutdown():
    os.kill(os.getpid(), signal.SIGTERM)
    reply = {'message': 'Server shutting down...'}
    return fastapi.Response(status_code=200, content= json.dumps(json_serializer(reply), indent = 4), media_type="application/json" )
####################################################

####################################################
def empty_call():
    return fastapi.Response(status_code=200, content='studia il manuale ( see /doc or /redoc )! (era RTFM!)')
####################################################

####################################################
def on_shutdown():
    # before shutdown operations
    logging.info('Crawler server shutting down...')
####################################################

####################################################
def on_startup():
    # operations to obe done before servicing requests
    myOs = ' ('+platform.release()+'/'+platform.version()+')'
    logging.info('Crawler server starting: ' + __file__+ myOs)
    pass
####################################################

####################################################
async def lifespan(app: FastAPI):
    on_startup()
    yield
    on_shutdown()
    return
####################################################

description = """
Crawler API can be used to download web pages, get back the html source and store either html source and/or browser screenshot in a object store.

## Available methods:
* **crawl** - The actual web crawler.
* **inspect** - Checks a website and looks for keywords specified in config file.
* **shutdown** - Shutdown the API service.

The startup and running parameters of the server are set up in crawlerConfig.yaml

Documentation is available either in Swagger format ( /doc ) or Redoc ( /redoc )

"""
tags_metadata = [
    {
        "name": "crawl",
        "description": "## Operations with webpages. \n\n## Input parameters:\n\n**url**: url of the page to be downloaded. If schema is missing, http:// will be used. Redirections are handled according to the selected method.(mandatory)\n\n**method**: specify httpStream or htmlSource. The first method gives back the html code extracted from TCP stream coming from the HTTP(S) GET, in base64 encoding. The second method asks Selenium, via Chrome Browser, to extract the page source of the webpage, in base64 encoding.(mandatory)\n\n**saveObject**: requests store of the HTML source into objectstore.(optional)\n\n**saveScreenshot**: requests store of the webpage screenshot in PNG format, available only with htmlSource method. (optional))\n\n\n## Output parameters:\n\n**htmlPage**: base64 encoding of html content\n\n**length**: byte lenght of the encoded content\n\n**url**: the url that the crawler has been asked to download\n\n**requestedUrl**: the real url the crawler has attempted to contact (adding schema if missing)\n\n**realUrl**: the real url the crawler has been redirected to (head or body redirects)\n\n**object(Bucket|Id|Result)**: info about buckets, id and result of the base64 content stored in MinIO\n\n**screenshot(Bucket|Id|Result)**: info about buckets, id and result of the screenshot stored in MinIO\n\n**result**: result code (see crawlerConstants.py)\n\n**message**: error message, if present "
    },
    {
        "name": "inspect",
        "description": "This endpoint browses the requested url, looking for the keywords specified in YAML config file.",
    },
    {
        "name": "shutdown",
        "description": "This call actually shutdown the API server. The server restarts automagically after 10 seconds.",
    },
    {
        "name": "default",
        "description": "The home page of this server.",
    },
]

app = fastapi.FastAPI(   title="CNR-ANAC Web Crawler",
    description=description,
    summary="Web pages crawler.",
    version=C.LIB_VERSION,
    terms_of_service="http://www.cnr.it/",
    contact={
        "name": "CNR - National Research Council of Italy",
        "url": "http://www.cnr.it/",
        "email": "ivan.duca@cnr.it",
    },
    license_info={
        "name": "Apache 2.0",
        "url": "https://www.apache.org/licenses/LICENSE-2.0.html",
    },
    openapi_tags=tags_metadata,
    lifespan=lifespan,
    docs_url="/doc", 
    redoc_url="/redoc"
)
