from __future__ import annotations

import uuid
from pathlib import Path

from core.dependency_graph import DEPENDENCY_GRAPH_VERSION, DependencyGraph, ProjectDependencyGraphBuilder


def test_django_dependency_graph_links_models_serializers_views_urls_and_services() -> None:
    root = graph_workspace("django")
    app = root / "shop"
    app.mkdir()
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "models.py").write_text(
        """
from django.db import models

class Product(models.Model):
    name = models.CharField(max_length=64)
""",
        encoding="utf-8",
    )
    (app / "serializers.py").write_text(
        """
from rest_framework import serializers
from .models import Product

class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ["id", "name"]
""",
        encoding="utf-8",
    )
    (app / "services.py").write_text(
        """
from .models import Product

def publish_product(product: Product) -> bool:
    return Product.objects.filter(id=product.id).exists()
""",
        encoding="utf-8",
    )
    (app / "views.py").write_text(
        """
from rest_framework.viewsets import ModelViewSet
from .models import Product
from .serializers import ProductSerializer
from .services import publish_product

class ProductViewSet(ModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer

    def perform_create(self, serializer):
        product = serializer.save()
        publish_product(product)
""",
        encoding="utf-8",
    )
    (app / "urls.py").write_text(
        """
from django.urls import path
from .views import ProductViewSet

urlpatterns = [
    path("products/", ProductViewSet.as_view({"get": "list"})),
]
""",
        encoding="utf-8",
    )

    graph = ProjectDependencyGraphBuilder(root).build()

    assert _node(graph, "Product").kind == "model"
    assert _node(graph, "ProductSerializer").kind == "serializer"
    assert _node(graph, "ProductViewSet").kind == "view"
    assert _node(graph, "publish_product").kind == "service"

    assert _edge_exists(graph, "ProductSerializer", "Product", "serializes")
    assert _edge_exists(graph, "ProductViewSet", "ProductSerializer", "uses_serializer")
    assert _edge_exists(graph, "ProductViewSet", "Product", "queries_model")
    assert _edge_exists(graph, "ProductViewSet", "publish_product", "uses_service")
    assert _edge_exists(graph, "products/", "ProductViewSet", "routes_to")
    assert _edge_exists(graph, "views.py", "ProductSerializer", "imports")


def test_react_dependency_graph_links_routes_components_and_services() -> None:
    root = graph_workspace("react")
    src = root / "src"
    pages = src / "pages"
    services = src / "services"
    pages.mkdir(parents=True)
    services.mkdir(parents=True)
    (services / "api.ts").write_text(
        """
export async function fetchUsers() {
  return fetch("/api/users");
}
""",
        encoding="utf-8",
    )
    (pages / "Dashboard.tsx").write_text(
        """
import { useEffect } from "react";
import { fetchUsers } from "../services/api";

export default function Dashboard() {
  useEffect(() => {
    fetchUsers();
  }, []);
  return <div>Dashboard</div>;
}
""",
        encoding="utf-8",
    )
    (src / "App.tsx").write_text(
        """
import { Routes, Route } from "react-router-dom";
import Dashboard from "./pages/Dashboard";

export default function App() {
  return (
    <Routes>
      <Route path="/dashboard" element={<Dashboard />} />
    </Routes>
  );
}
""",
        encoding="utf-8",
    )

    graph = ProjectDependencyGraphBuilder(root).build()

    assert _node(graph, "Dashboard").framework == "react"
    assert _node(graph, "fetchUsers").kind == "service"
    assert _edge_exists(graph, "Dashboard", "fetchUsers", "uses_service")
    assert _edge_exists(graph, "/dashboard", "Dashboard", "routes_to")
    assert _edge_exists(graph, "App.tsx", "Dashboard", "imports")


def test_dependency_graph_exports_rag_ready_records() -> None:
    root = graph_workspace("rag")
    (root / "models.py").write_text(
        """
from django.db import models

class Account(models.Model):
    pass
""",
        encoding="utf-8",
    )

    graph = ProjectDependencyGraphBuilder(root).build()
    payload = graph.to_dict()
    records = graph.to_rag_documents()

    assert payload["version"] == DEPENDENCY_GRAPH_VERSION
    assert payload["nodes"]
    assert payload["edges"]
    assert records
    assert records[0]["metadata"]["graph_version"] == DEPENDENCY_GRAPH_VERSION
    assert "document" in records[0]


def _node(graph: DependencyGraph, name: str):
    matches = [node for node in graph.nodes.values() if node.name == name]
    assert matches, f"Expected graph node named {name}"
    return matches[0]


def _edge_exists(graph: DependencyGraph, source_name: str, target_name: str, relationship: str) -> bool:
    for edge in graph.edges:
        source = graph.nodes[edge.source]
        target = graph.nodes[edge.target]
        if source.name == source_name and target.name == target_name and edge.relationship == relationship:
            return True
    return False


def graph_workspace(prefix: str) -> Path:
    root = Path("tests/cache_workspace") / f"dependency_graph_{prefix}_{uuid.uuid4().hex}"
    root.mkdir(parents=True)
    return root.resolve()
