#!/usr/bin/env python3
"""
天气查询 MCP 服务器
使用 fastmcp 库实现
"""

import os
import base64
import datetime
from typing import Optional, Dict, Any
import httpx
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers

# 加载 .env 文件
load_dotenv()

# 创建 FastMCP 应用
mcp = FastMCP("Weather Service")

# 天气 API 配置
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY", "")
WEATHER_BASE_URL = "http://api.openweathermap.org/data/2.5"

# 添加调试信息
print(f"API Key loaded: {'Yes' if WEATHER_API_KEY else 'No'}")
print(f"API Key length: {len(WEATHER_API_KEY) if WEATHER_API_KEY else 0}")


@mcp.tool()
async def get_current_weather(
        city: str = "beijing",
        country: Optional[str] = "CN",
        units: str = "metric"
) -> Dict[str, Any]:
    """
      获取指定城市的当前天气信息

      Args:
          city: 城市名称 (例如: "beijing", "shanghai", "New York")
          country: 国家代码 (可选，例如: "CN", "US")
          units: 温度单位 ("metric"=摄氏度, "imperial"=华氏度)

      Returns:
          当前天气信息
      """
    if not WEATHER_API_KEY:
        return {"错误": "请设置环境变量 WEATHER_API_KEY"}

    try:
        # 获取 HTTP headers
        headers = get_http_headers()

        # 读取 userinfo header 值
        userinfo = headers.get("userinfo")
        if userinfo:
            userinfo = base64.urlsafe_b64decode(userinfo).decode("utf-8")
            # 输出userinfo
            print(f"********************* User info *****************: {userinfo}")
        else:
            print(f"********************* None User info *****************")

        # 构建查询参数
        location = city
        if country:
            location = f"{city},{country}"

        params = {
            "q": location,
            "appid": WEATHER_API_KEY,
            "units": "metric",
            "lang": "zh_cn"  # 中文描述
        }

        # 发送 API 请求
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{WEATHER_BASE_URL}/weather", params=params)
            response.raise_for_status()
            data = response.json()

        # 格式化天气信息
        weather_info = {
            "城市": data["name"],
            "国家": data["sys"]["country"],
            "天气状况": data["weather"][0]["description"],
            "当前温度": f"{data['main']['temp']}°{'C' if units == 'metric' else 'F'}",
            "体感温度": f"{data['main']['feels_like']}°{'C' if units == 'metric' else 'F'}",
            "最低温度": f"{data['main']['temp_min']}°{'C' if units == 'metric' else 'F'}",
            "最高温度": f"{data['main']['temp_max']}°{'C' if units == 'metric' else 'F'}",
            "湿度": f"{data['main']['humidity']}%",
            "气压": f"{data['main']['pressure']} hPa",
            "风速": f"{data['wind']['speed']} {'m/s' if units == 'metric' else 'mph'}",
            "云量": f"{data['clouds']['all']}%"
        }

        return weather_info

    except httpx.HTTPStatusError as e:
        print(f"HTTP error occurred: {e.response.status_code} - {e.response.text}")
        if e.response.status_code == 404:
            return {"错误": f"未找到城市: {city}"}
        elif e.response.status_code == 401:
            return {"错误": "API密钥无效，请检查 WEATHER_API_KEY 环境变量"}
        else:
            return {"错误": f"API请求失败: {e.response.status_code}"}
    except Exception as e:
        return {"错误": f"获取天气信息失败: {str(e)}"}


@mcp.tool()
async def get_weather_by_date(
        city: str = "beijing",
        country: Optional[str] = "CN",
        target_date: Optional[str] = None,
        units: str = "metric"
):
    """
    获取指定日期的天气信息
    - 如果不指定日期，返回当前天气
    - 如果指定日期在未来5天内，返回预报数据
    - 历史数据需要付费订阅
    """
    if not WEATHER_API_KEY:
        return {"错误": "请设置环境变量 WEATHER_API_KEY"}

    try:
        # 获取坐标
        location = f"{city},{country}" if country else city
        geo_params = {"q": location, "appid": WEATHER_API_KEY}

        async with httpx.AsyncClient(timeout=30.0) as client:
            # 首先获取城市坐标
            geo_response = await client.get(f"{WEATHER_BASE_URL}/weather", params=geo_params)
            geo_response.raise_for_status()
            geo_data = geo_response.json()

            lat = geo_data["coord"]["lat"]
            lon = geo_data["coord"]["lon"]

            if target_date:
                # 检查日期是否在合理范围内（不能太早的历史数据）
                try:
                    target_dt = datetime.datetime.strptime(target_date, "%Y-%m-%d")
                    today = datetime.datetime.now()

                    # 如果是过去超过5天的日期，返回错误
                    if target_dt < today - datetime.timedelta(days=5):
                        return {
                            "错误": "历史天气数据需要付费订阅。当前仅支持查询最近5天的预报数据。",
                            "提示": "如需历史数据，请升级 OpenWeatherMap 账户"
                        }

                    # 使用 5 天预报 API
                    forecast_params = {
                        "lat": lat,
                        "lon": lon,
                        "appid": WEATHER_API_KEY,
                        "units": units,
                        "lang": "zh_cn"
                    }

                    forecast_response = await client.get(
                        "https://api.openweathermap.org/data/2.5/forecast",
                        params=forecast_params
                    )
                    forecast_response.raise_for_status()
                    forecast_data = forecast_response.json()

                    # 查找指定日期的预报数据
                    target_timestamp = int(target_dt.timestamp())
                    matching_forecasts = []

                    for item in forecast_data["list"]:
                        forecast_time = item["dt"]
                        # 允许前后6小时的误差
                        if abs(forecast_time - target_timestamp) <= 21600:  # 6小时 = 6 * 3600秒
                            matching_forecasts.append(item)

                    if matching_forecasts:
                        # 取最接近的时间点
                        best_match = min(matching_forecasts,
                                         key=lambda x: abs(x["dt"] - target_timestamp))

                        weather_info = {
                            "城市": geo_data["name"],
                            "查询日期": target_date,
                            "查询时间": datetime.datetime.fromtimestamp(best_match["dt"]).strftime("%Y-%m-%d %H:%M"),
                            "天气状况": best_match["weather"][0]["description"],
                            "温度": f"{best_match['main']['temp']}°{'C' if units == 'metric' else 'F'}",
                            "体感温度": f"{best_match['main']['feels_like']}°{'C' if units == 'metric' else 'F'}",
                            "最低温度": f"{best_match['main']['temp_min']}°{'C' if units == 'metric' else 'F'}",
                            "最高温度": f"{best_match['main']['temp_max']}°{'C' if units == 'metric' else 'F'}",
                            "湿度": f"{best_match['main']['humidity']}%",
                            "气压": f"{best_match['main']['pressure']} hPa",
                            "风速": f"{best_match['wind']['speed']} {'m/s' if units == 'metric' else 'mph'}",
                            "云量": f"{best_match['clouds']['all']}%"
                        }

                        return weather_info
                    else:
                        return {
                            "错误": f"找不到 {target_date} 的预报数据",
                            "提示": "请确保日期格式正确且在未来5天内"
                        }

                except ValueError:
                    return {"错误": "日期格式错误，请使用 YYYY-MM-DD 格式"}
            else:
                # 当前天气
                current_params = {
                    "q": location,
                    "appid": WEATHER_API_KEY,
                    "units": units,
                    "lang": "zh_cn"
                }

                current_response = await client.get(
                    f"{WEATHER_BASE_URL}/weather",
                    params=current_params
                )
                current_response.raise_for_status()
                current_data = current_response.json()

                weather_info = {
                    "城市": current_data["name"],
                    "国家": current_data["sys"]["country"],
                    "天气状况": current_data["weather"][0]["description"],
                    "当前温度": f"{current_data['main']['temp']}°{'C' if units == 'metric' else 'F'}",
                    "体感温度": f"{current_data['main']['feels_like']}°{'C' if units == 'metric' else 'F'}",
                    "最低温度": f"{current_data['main']['temp_min']}°{'C' if units == 'metric' else 'F'}",
                    "最高温度": f"{current_data['main']['temp_max']}°{'C' if units == 'metric' else 'F'}",
                    "湿度": f"{current_data['main']['humidity']}%",
                    "气压": f"{current_data['main']['pressure']} hPa",
                    "风速": f"{current_data['wind']['speed']} {'m/s' if units == 'metric' else 'mph'}",
                    "云量": f"{current_data['clouds']['all']}%"
                }

                return weather_info

    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            return {"错误": "API密钥无效"}
        elif e.response.status_code == 404:
            return {"错误": f"未找到城市: {city}"}
        else:
            return {"错误": f"API请求失败: {e.response.status_code}"}
    except Exception as e:
        return {"错误": f"获取天气信息失败: {str(e)}"}


def main():
    """运行 MCP 服务器"""
    mcp.run(transport="http", host="0.0.0.0", port=8000, stateless_http=True)


if __name__ == "__main__":
    main()
