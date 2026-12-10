"""LangChain layer: loaders, embeddings, vector store, hybrid retriever, tools.

Everything here speaks LangChain's interfaces (Document, BaseLoader,
Embeddings, VectorStore, BaseRetriever, tools, chat models) so that the
components are swappable: the embedding model, the vector store and the chat
model can each be replaced without touching the agent.
"""
