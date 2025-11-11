#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RedInsight 小红书发布服务
基于jired-poster项目的发布接口
"""

import os
import tempfile
import time
import base64
from pathlib import Path
from typing import List, Optional, Dict, Any
from datetime import datetime

from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import asyncio
import aiofiles
from PIL import Image, ImageDraw, ImageFont
import io

app = FastAPI(title="RedInsight Publisher API", version="1.0.0")

# 添加CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 配置
UPLOAD_FOLDER = tempfile.mkdtemp(prefix='redinsight_upload_')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

class PublishRequest(BaseModel):
    title: str
    content: str
    image_data: Optional[str] = None  # base64编码的图片
    analysis_data: Optional[Dict[str, Any]] = None
    auto_generate_image: bool = True
    publish_platform: str = "xiaohongshu"  # 发布平台

class PublishResponse(BaseModel):
    success: bool
    message: str
    post_id: Optional[str] = None
    preview_image: Optional[str] = None

def create_report_image(analysis_data: Dict[str, Any], keyword: str) -> str:
    """
    创建数据分析报告图片
    基于Canvas的逻辑，但使用PIL生成
    """
    # 创建画布 (小红书推荐尺寸: 1080x1350)
    width, height = 1080, 1350
    img = Image.new('RGB', (width, height), '#FF2442')
    draw = ImageDraw.Draw(img)
    
    # 创建渐变背景（简化版）
    for y in range(height):
        ratio = y / height
        r = int(255 * (1 - ratio) + 255 * ratio)
        g = int(36 * (1 - ratio) + 107 * ratio)
        b = int(66 * (1 - ratio) + 122 * ratio)
        color = (r, g, b)
        draw.line([(0, y), (width, y)], fill=color)
    
    # 添加半透明白色背景
    overlay = Image.new('RGBA', (width, height), (255, 255, 255, 240))
    img = Image.alpha_composite(img.convert('RGBA'), overlay).convert('RGB')
    
    # 白色内容区域
    content_margin = 80
    draw.rectangle([
        content_margin, 120, 
        width - content_margin, height - 120
    ], fill='white')
    
    try:
        # 加载字体（macOS系统字体）
        title_font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 60)
        keyword_font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 48) 
        data_font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 32)
        label_font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 24)
    except:
        # 降级到默认字体
        title_font = ImageFont.load_default()
        keyword_font = ImageFont.load_default()
        data_font = ImageFont.load_default()
        label_font = ImageFont.load_default()
    
    # 标题
    title_text = "小红书数据洞察"
    title_bbox = draw.textbbox((0, 0), title_text, font=title_font)
    title_width = title_bbox[2] - title_bbox[0]
    draw.text(
        ((width - title_width) // 2, 200),
        title_text,
        fill='#FF2442',
        font=title_font
    )
    
    # 关键词
    keyword_text = f'"{keyword}"'
    keyword_bbox = draw.textbbox((0, 0), keyword_text, font=keyword_font)
    keyword_width = keyword_bbox[2] - keyword_bbox[0]
    draw.text(
        ((width - keyword_width) // 2, 280),
        keyword_text,
        fill='#333333',
        font=keyword_font
    )
    
    # 数据卡片区域
    card_y = 400
    card_width = 300
    card_height = 120
    gap = 60
    
    # 数据项
    data_items = [
        ("热度指数", str(analysis_data.get('热度指数', 85)), "🔥"),
        ("内容数量", str(analysis_data.get('内容数量', '1.2K')), "📝"),
        ("平均点赞", f"{analysis_data.get('平均点赞', 8500)//1000:.1f}K", "❤️"),
        ("互动率", str(analysis_data.get('互动率', '12.3%')), "💬")
    ]
    
    for i, (label, value, icon) in enumerate(data_items):
        x = 150 + (i % 2) * (card_width + gap)
        y = card_y + (i // 2) * (card_height + gap)
        
        # 卡片背景
        draw.rectangle([x, y, x + card_width, y + card_height], fill='#f8f9fa')
        
        # 图标
        draw.text((x + 20, y + 30), icon, fill='black', font=data_font)
        
        # 数值
        draw.text((x + 70, y + 35), value, fill='#FF2442', font=data_font)
        
        # 标签
        draw.text((x + 70, y + 70), label, fill='#666666', font=label_font)
    
    # 洞察信息
    insight_y = 1000
    user_group = analysis_data.get('用户群体', '18-35岁')
    best_time = analysis_data.get('最佳发布时间', '晚上8-10点')
    business_value = analysis_data.get('商业价值', '高')
    
    insight_text = f"🎯 AI洞察: {user_group} | {best_time} | 商业价值{business_value}"
    insight_bbox = draw.textbbox((0, 0), insight_text, font=label_font)
    insight_width = insight_bbox[2] - insight_bbox[0]
    draw.text(
        ((width - insight_width) // 2, insight_y),
        insight_text,
        fill='#666666',
        font=label_font
    )
    
    # 底部信息
    footer_text = f"RedInsight 数据分析平台 · {datetime.now().strftime('%Y-%m-%d')}"
    footer_bbox = draw.textbbox((0, 0), footer_text, font=label_font)
    footer_width = footer_bbox[2] - footer_bbox[0]
    draw.text(
        ((width - footer_width) // 2, height - 100),
        footer_text,
        fill='#999999',
        font=label_font
    )
    
    # 保存图片到临时文件
    timestamp = int(time.time())
    filename = f"redinsight_report_{timestamp}.jpg"
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    img.save(filepath, 'JPEG', quality=95)
    
    return filepath

def generate_xhs_content(keyword: str, analysis_data: Dict[str, Any]) -> tuple[str, str]:
    """
    根据分析数据生成小红书发布内容
    返回 (标题, 正文内容)
    """
    heat_index = analysis_data.get('热度指数', 85)
    user_group = analysis_data.get('用户群体', '18-35岁')
    business_value = analysis_data.get('商业价值', '高')
    best_time = analysis_data.get('最佳发布时间', '晚上8-10点')
    content_count = analysis_data.get('内容数量', 1250)
    avg_likes = analysis_data.get('平均点赞', 8500)
    
    # 生成标题
    heat_emoji = "🔥" if heat_index > 80 else "📈" if heat_index > 60 else "💡"
    titles = [
        f"{heat_emoji} {keyword}数据大揭秘！{heat_index}分超高热度",
        f"震惊！{keyword}竟然这么火？{content_count}条内容分析",
        f"{keyword}爆火数据分析！{user_group}必看",
        f"数据说话！{keyword}的{business_value}商业价值分析"
    ]
    
    title = titles[hash(keyword) % len(titles)]
    
    # 生成正文内容
    content = f"""📊 {keyword}数据洞察报告

🔥 热度指数：{heat_index}分
📝 内容数量：{content_count}条
❤️ 平均点赞：{avg_likes//1000:.1f}K
👥 目标用户：{user_group}

⏰ 最佳发布时间：{best_time}
💰 商业价值：{business_value}

📈 数据说明：
✨ 该话题在小红书平台表现优异
✨ 内容创作者关注度持续上升  
✨ 用户互动积极，变现潜力大

🎯 创作建议：
• 把握黄金发布时间
• 针对目标用户精准创作
• 结合热门趋势提升曝光

#数据分析 #{keyword} #小红书运营 #内容创作 #RedInsight

---
📊 数据来源：RedInsight数据平台
🤖 AI驱动的专业分析"""
    
    return title, content

async def simulate_xhs_publish(title: str, content: str, image_path: str) -> Dict[str, Any]:
    """
    模拟小红书发布过程
    实际应用中这里会调用真实的小红书API
    """
    # 模拟发布延迟
    await asyncio.sleep(2)
    
    # 模拟成功发布
    post_id = f"xhs_{int(time.time())}"
    
    return {
        "success": True,
        "post_id": post_id,
        "message": "发布成功",
        "platform": "xiaohongshu",
        "title": title,
        "content_preview": content[:50] + "...",
        "image_path": image_path,
        "publish_time": datetime.now().isoformat()
    }

@app.get("/")
async def root():
    return {
        "message": "RedInsight Publisher API",
        "version": "1.0.0",
        "status": "running",
        "supported_platforms": ["xiaohongshu"]
    }

@app.post("/api/publish", response_model=PublishResponse)
async def publish_content(request: PublishRequest):
    """
    发布内容到小红书
    """
    try:
        keyword = request.title
        analysis_data = request.analysis_data or {}
        
        print(f"🚀 开始发布内容: {keyword}")
        
        # 1. 生成小红书内容
        title, content = generate_xhs_content(keyword, analysis_data)
        
        # 2. 创建报告图片
        image_path = None
        if request.auto_generate_image:
            print("🎨 生成数据报告图片...")
            image_path = create_report_image(analysis_data, keyword)
        elif request.image_data:
            # 处理用户上传的图片
            image_data = base64.b64decode(request.image_data)
            timestamp = int(time.time())
            image_path = os.path.join(UPLOAD_FOLDER, f"user_image_{timestamp}.jpg")
            async with aiofiles.open(image_path, 'wb') as f:
                await f.write(image_data)
        
        # 3. 模拟发布到小红书
        if image_path:
            print("📱 发布到小红书...")
            publish_result = await simulate_xhs_publish(title, content, image_path)
            
            if publish_result["success"]:
                print(f"✅ 发布成功! Post ID: {publish_result['post_id']}")
                
                # 读取图片并转换为base64用于预览
                with open(image_path, 'rb') as f:
                    image_data = base64.b64encode(f.read()).decode()
                
                return PublishResponse(
                    success=True,
                    message=f"内容已成功发布到小红书! 预计{analysis_data.get('用户群体', '用户')}会很感兴趣",
                    post_id=publish_result["post_id"],
                    preview_image=f"data:image/jpeg;base64,{image_data}"
                )
            else:
                raise HTTPException(status_code=500, detail=publish_result.get("message", "发布失败"))
        else:
            raise HTTPException(status_code=400, detail="需要提供图片")
            
    except Exception as e:
        print(f"❌ 发布失败: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/generate-content")
async def generate_content(request: dict):
    """
    仅生成内容，不发布
    """
    try:
        keyword = request.get('keyword', '')
        analysis_data = request.get('analysis_data', {})
        
        if not keyword:
            raise HTTPException(status_code=400, detail="keyword is required")
        
        title, content = generate_xhs_content(keyword, analysis_data)
        
        return {
            "success": True,
            "title": title,
            "content": content,
            "analysis_data": analysis_data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/health")
async def health_check():
    """健康检查接口"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "upload_folder": UPLOAD_FOLDER
    }

if __name__ == "__main__":
    print("🚀 启动 RedInsight 发布服务...")
    print("📱 支持平台: 小红书")
    print("🔗 健康检查: http://localhost:8002/api/health")
    
    uvicorn.run(
        "publisher_api:app",
        host="0.0.0.0",
        port=8002,
        reload=True,
        access_log=True
    )