FROM python:3.12-slim
RUN apt-get update && apt-get install -y curl unzip && \
    curl -fsSL https://rclone.org/install.sh | bash && \
    pip install flask requests
WORKDIR /app
COPY app.py template.html ./
EXPOSE 5000
CMD ["python", "app.py"]
