FROM node:24-alpine
WORKDIR /app
COPY package.json ./
COPY src ./src
COPY public ./public
ENV DB_PATH=/data/bridge.db
VOLUME /data
EXPOSE 8787
CMD ["node", "src/server.js"]
