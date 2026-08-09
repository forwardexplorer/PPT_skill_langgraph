import requests
import os
from .utils import PPTState, OUTPUT_DIR

ICON_DIR = os.path.join(OUTPUT_DIR, "icons")
os.makedirs(ICON_DIR, exist_ok=True)

def download_icons(state: PPTState) -> PPTState:
    if state.get("error"):
        return state
    
    outline = state["outline"]
    icons_to_download = set()
    
    # 提取所有页面中的 icon_keyword
    for slide in outline.get("slides", []):
        keyword = slide.get("icon_keyword")
        if keyword:
            icons_to_download.add(keyword.strip().lower())
    
    downloaded = {}
    for keyword in icons_to_download:
        try:
            # 使用 Iconify API 获取 SVG
            # 格式: https://api.iconify.design/{prefix}/{icon}.svg
            # 这里简单假设全部使用 "mdi" 前缀（Material Design Icons），可根据需要扩展
            url = f"https://api.iconify.design/mdi/{keyword}.svg"
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                filename = f"{keyword}.svg"
                filepath = os.path.join(ICON_DIR, filename)
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(resp.text)
                downloaded[keyword] = filepath
            else:
                # 如果找不到，使用默认图标
                default_url = "https://api.iconify.design/mdi/file-document-outline.svg"
                resp = requests.get(default_url)
                filename = f"{keyword}.svg"
                filepath = os.path.join(ICON_DIR, filename)
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(resp.text)
                downloaded[keyword] = filepath
        except Exception as e:
            print(f"下载图标 {keyword} 失败: {e}")
    
    state["downloaded_icons"] = downloaded
    return state