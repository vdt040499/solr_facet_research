docker exec solr_9 /opt/solr/docker/scripts/precreate-core topic_140975 /opt/solr/server/solr/configsets/wordcloud_config

docker-compose restart solr_9
