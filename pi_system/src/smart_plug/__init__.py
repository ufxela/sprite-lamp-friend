"""Thin wrappers - keep import stable: from smart_plug import get_plug"""
from .base import get_plug, PlugBase, MockPlug, KasaPlug, TapoPlug
__all__ = ["get_plug","PlugBase","MockPlug","KasaPlug","TapoPlug"]
