"""
Redis vector store.
"""
from __future__ import annotations


from langchain_core.documents import Document
from redisvl.redis.utils import convert_bytes
from redisvl.query import FilterQuery

from langchain_redis.vectorstores import RedisVectorStore as LangChainRedisVectorStore


class RedisVectorStore(LangChainRedisVectorStore):
    """
    Redis vector store integration.
    """

    def query_search(
        self,
        k=4,
        filter=None,
        sort_by=None,
        offset=0,
    ) -> list[Document]:
        """
        Return docs based on the provided query.

        k: int, default=4
            Number of documents to return.
        filter: str, default=None
            A filter expression to apply to the query.
        sort_by: str, default=None
            A field to sort the results by.

        returns:
            A list of Documents most matching the query.
        """
        from chatterbot import ChatBot

        return_fields = [
            self.config.content_field
        ]
        return_fields += [
            field.name
            for field in self._index.schema.fields.values()
            if field.name
            not in [self.config.embedding_field, self.config.content_field]
        ]

        query = FilterQuery(
            return_fields=return_fields,
            num_results=k,
            filter_expression=filter,
            sort_by=sort_by,
        )
        query.paging(offset, k)

        try:
            results = self._index.query(query)
        except Exception as e:
            raise ChatBot.ChatBotException(f'Error querying index: {query}') from e

        if results:
            with self._index.client.pipeline(transaction=False) as pipe:
                for document in results:
                    pipe.hgetall(document['id'])
                full_documents = convert_bytes(pipe.execute())
        else:
            full_documents = []

        # Python 3.14 compatibility workaround: the inherited helper fails with
        # the current dependency stack. Remove this conversion once upstream
        # _prepare_docs_full supports Python 3.14.
        documents = []
        for result, full_document in zip(results, full_documents):
            if full_document is None:
                continue

            metadata = {
                key: value
                for key, value in full_document.items()
                if key not in [self.config.content_field, self.config.embedding_field]
            }
            documents.append(
                Document(
                    id=result[self.config.id_field],
                    page_content=full_document[self.config.content_field],
                    metadata=metadata,
                )
            )

        return documents
