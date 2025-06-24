FROM python:3

COPY . /opt/app
WORKDIR /opt/app

RUN pip install -r requirements.txt

EXPOSE 8888

CMD [ "./run-server.sh" ]