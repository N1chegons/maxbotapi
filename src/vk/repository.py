import json
from typing import Optional, Dict, Any
import subprocess
from urllib.parse import quote
import random
import requests
from pathlib import Path
from aiofiles import os
from src.logger_config import setup_logger
from src.max.utils import get_s3_client
from src.config import settings
import asyncio
import re
from playwright.async_api import async_playwright

import warnings
from src.vk.wall_sync import WallSyncService
from src.vk.weekly_cache import WeeklyCache

warnings.filterwarnings("ignore", category=RuntimeWarning)

logger = setup_logger('vk_publisher', 'vk_publisher', 'vk_publisher.log')


class VkIntegrationNew:
    def __init__(self):
        self.channel_id = "-70970272101791"
        self.bot_token = settings.MAX_BOT_TOKEN
        self.token = settings.VK_ACCESS_TOKEN
        self.group_id = settings.VK_GROUP_ID

        self.current_video_index = 0
        self.video_links = []
        self.clips_file = "clips_links.txt"

        self.playlist = [
            "https://vkvideo.ru/playlist/420142_35",
            "https://vkvideo.ru/playlist/420142_34",
            "https://vkvideo.ru/playlist/420142_28",
            "https://vkvideo.ru/playlist/420142_26",
            "https://vkvideo.ru/playlist/420142_22",
            "https://vkvideo.ru/playlist/420142_20",
            "https://vkvideo.ru/playlist/420142_17",
            "https://vkvideo.ru/playlist/420142_15",
            "https://vkvideo.ru/playlist/420142_13",
            "https://vkvideo.ru/playlist/420142_12"
        ]

        self.scheduled_playlists = {
            "Работаев": "https://vkvideo.ru/playlist/-141287828_2",
            "Неповинных": "https://vkvideo.ru/playlist/-141287828_3",
            "Прохоров": "https://vkvideo.ru/playlist/-141287828_4"
        }

    # ... (методы VkIntegrationNew остаются без изменений) ...

    def get_video_links_from_playlist(self, playlist_url: str) -> list:
        try:
            result = subprocess.run(
                ["yt-dlp", "--flat-playlist", "--print", "webpage_url", playlist_url],
                capture_output=True, text=True, timeout=120
            )
            if result.returncode != 0:
                print(f"Ошибка yt-dlp: {result.stderr}")
                return []
            links = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            return links
        except Exception as e:
            print(f"Ошибка: {e}")
            return []

    def get_all_video_links(self) -> list:
        all_links = []
        for playlist_url in self.playlist:
            print(f"Обработка {playlist_url}...")
            links = self.get_video_links_from_playlist(playlist_url)
            all_links.extend(links)
            print(f"  Найдено {len(links)} видео")
        print(f"\n📊 ИТОГО: {len(all_links)} видео")
        return all_links

    def send_to_channel(self, text: str):
        url = f"https://platform-api.max.ru/messages?chat_id={self.channel_id}"
        headers = {
            "Authorization": f"{self.bot_token}",
            "Content-Type": "application/json"
        }
        payload = {"text": text}
        response = requests.post(url, headers=headers, json=payload, timeout=20)
        response.raise_for_status()
        return response.json()

    def send_random_video(self):
        try:
            if not self.video_links:
                with open("video_links.txt", "r") as f:
                    self.video_links = f.read().splitlines()
                self.video_links = [link.replace('vk.com', 'vk.ru') for link in self.video_links]
                random.shuffle(self.video_links)
            if not self.video_links:
                return None
            video_url = self.video_links[self.current_video_index]
            self.current_video_index = (self.current_video_index + 1) % len(self.video_links)
            if self.current_video_index == 0:
                random.shuffle(self.video_links)
            message = f"🎬\n\n{video_url}"
            self.send_to_channel(message)
            return video_url
        except Exception as e:
            print(f"❌ Ошибка: {e}")
            return None

    async def update_clips(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto("https://vk.ru/clips/plangod", timeout=60000)
            for _ in range(5):
                await page.evaluate("window.scrollBy(0, window.innerHeight)")
                await asyncio.sleep(2)
            links = await page.evaluate('''() => {
                const items = document.querySelectorAll('a[href*="clip-"]');
                const result = [];
                items.forEach(a => {
                    let href = a.getAttribute('href');
                    if (href && href.includes('clip-') && !href.includes('search')) {
                        result.push(href);
                    }
                });
                return [...new Set(result)];
            }''')
            await browser.close()
            clean_links = []
            for link in links:
                match = re.search(r'(clip-\d+_\d+)', link)
                if match:
                    clean_links.append(f"https://vk.com/{match.group(1)}")
            if clean_links:
                with open(self.clips_file, "w") as f:
                    f.write("\n".join(clean_links))
                print(f"✅ Сохранено {len(clean_links)} клипов")
            else:
                print("❌ Клипы не найдены")

    def send_random_clip(self):
        try:
            if not os.path.exists(self.clips_file):
                print("❌ Файл с клипами не найден")
                return
            with open(self.clips_file, "r") as f:
                clips = f.read().splitlines()
            if not clips:
                print("❌ Нет клипов в файле")
                return
            clip_url = random.choice(clips)
            clip_url = clip_url.replace('vk.com', 'vk.ru')
            url = f"https://platform-api.max.ru/messages?chat_id={self.channel_id}"
            headers = {"Authorization": self.bot_token, "Content-Type": "application/json"}
            payload = {"text": f"🎬\n\n{clip_url}"}
            response = requests.post(url, headers=headers, json=payload, timeout=20)
            if response.status_code == 200:
                print(f"✅ Отправлен клип")
            else:
                print(f"❌ Ошибка отправки: {response.status_code}")
        except Exception as e:
            print(f"❌ Ошибка: {e}")

    def get_random_video_from_playlist(self, playlist_url: str) -> Any | None:
        links = self.get_video_links_from_playlist(playlist_url)
        if not links:
            return None
        return random.choice(links)

    def post_scheduled_video(self, playlist_name: str):
        playlist_url = self.scheduled_playlists.get(playlist_name)
        if not playlist_url:
            print(f"❌ Плейлист {playlist_name} не найден")
            return

        video_url = self.get_random_video_from_playlist(playlist_url)
        if not video_url:
            print(f"❌ Нет видео в плейлисте {playlist_name}")
            return

        message = f"🎬\n{video_url}"
        self.send_to_channel(message)
        print(f"✅ Отправлено видео из плейлиста {playlist_name}")


class VkIntegration:
    def __init__(self):
        self.channel_id = settings.MAX_CHANNEL_ID
        self.bot_token = settings.MAX_BOT_TOKEN
        self.token = settings.VK_ACCESS_TOKEN

        self.wall_sync = WallSyncService()
        self.weekly_cache_video = WeeklyCache(cache_file="/home/bots/maxbotapi/weekly_videos.json")
        self.weekly_cache_pdf = WeeklyCache(cache_file="/home/bots/maxbotapi/weekly_pdfs.json")

        self.s3 = get_s3_client()

        self.pdf_buckets = {
            "mod": "mod.nepovinnyh.ru",
            "fa": "fa.nepovinnyh.ru",
            "zh": "zh.nepovinnyh.ru",
            "soc": "soc.nepovinnyh.ru",
            "pt": "pt.nepovinnyh.ru",
        }

        self.pdf_prefixes = {
            "mod": "📘 Четвёртая модернизация России",
            "fa": "🕌 Передай привет иранскому другу",
            "zh": "🇨🇳 Передай привет китайскому другу",
            "soc": "Время социологии 😎",
            "pt": "🇧🇷 Есть друг из Анголы или Бразилии?",
        }

        # === ОБНОВЛЕННЫЕ ДАННЫЕ ОТ ЗАКАЗЧИКА ===
        self.video_prefixes = {
            "Машиностроение": "⚙️   Машиностроение России",
            "Педагогика": "📚   А ты знал?",
            "Питание": "📚   А ты знал?",
            "Строительство": "🏗️   Строительство России",
            "Логистика": "🚂   Прокатимся по России",
            "Специалисты": "Специалисты нужны😎",
            "Сила": "Сила и власть🚀  ",
            "Здоровье": "💉  ",
            "Красота": "Красота России❤️  ",
            "Социология": "Время социологии😎  ",
        }

        self.playlist_urls = {
            "Машиностроение": "https://vkvideo.ru/playlist/-216257056_1",
            "Педагогика": "https://vkvideo.ru/playlist/-216257056_2",
            "Питание": "https://vkvideo.ru/playlist/-216257056_3",
            "Строительство": "https://vkvideo.ru/playlist/-216257056_4",
            "Логистика": "https://vkvideo.ru/playlist/-216257056_5",
            "Специалисты": "https://vkvideo.ru/playlist/-216257056_6",
            "Сила": "https://vkvideo.ru/playlist/-216257056_7",
            "Здоровье": "https://vkvideo.ru/playlist/-216257056_8",
            "Красота": "https://vkvideo.ru/playlist/-216257056_9",
            "Социология": "https://vkvideo.ru/playlist/-216257056_10",
        }

        self.playlist_type1 = [
            "Здоровье",
            "Питание",
            "Логистика"
        ]

        self.playlist_type2 = [
            "Сила",
            "Строительство",
            "Машиностроение"  # Заказчик написал "Машины", но в словаре это "Машиностроение"
        ]

        self.playlist_type3 = ["Красота"]
        self.playlist_type4 = ["Педагогика"]
        self.playlist_type5 = ["Специалисты"]
        self.playlist_type6 = ["Социология"]
        # =======================================

        self.state_files = {
            "type1_index": "/home/bots/type1_index.txt",
            "type2_index": "/home/bots/type2_index.txt",
            "book_index": "/home/bots/book_index.txt",
        }

        self.video_cache_file = "/home/bots/video_cache.json"
        self.book_slugs_cache_file = "/home/bots/maxbotapi/book_slugs_cache.json"
        self.video_cache = self._load_video_cache()

        self.book_min = 9
        self.book_max = 48

    def _load_slugs_cache(self) -> Dict:
        try:
            with open(self.book_slugs_cache_file, "r") as f:
                return json.load(f)
        except:
            return {}

    def _save_slugs_cache(self, cache: Dict):
        with open(self.book_slugs_cache_file, "w") as f:
            json.dump(cache, f, indent=2)

    def _load_video_cache(self) -> Dict:
        try:
            with open(self.video_cache_file, "r") as f:
                return json.load(f)
        except:
            return {}

    def _save_video_cache(self):
        with open(self.video_cache_file, "w") as f:
            json.dump(self.video_cache, f, indent=2)

    def _get_next_index(self, file_path: str, max_index: int) -> int:
        try:
            with open(file_path, "r") as f:
                index = int(f.read().strip())
        except:
            index = 0

        next_index = (index + 1) % max_index
        with open(file_path, "w") as f:
            f.write(str(next_index))
        return index

    def get_next_playlist_type1(self) -> str:
        index = self._get_next_index(self.state_files["type1_index"], len(self.playlist_type1))
        return self.playlist_type1[index]

    def get_next_playlist_type2(self) -> str:
        index = self._get_next_index(self.state_files["type2_index"], len(self.playlist_type2))
        return self.playlist_type2[index]

    def get_playlist_type3(self) -> str:
        return random.choice(self.playlist_type3)

    def get_playlist_type4(self) -> str:
        return random.choice(self.playlist_type4)

    def get_playlist_type5(self) -> str:
        return random.choice(self.playlist_type5)

    def get_playlist_type6(self) -> str:
        return random.choice(self.playlist_type6)

    # ==================== КНИГИ (НОВЫЙ МЕТОД) ====================
    # (Методы get_next_book и get_article_slug_from_post оставляем как есть, они не менялись)
    def _get_current_book_number(self) -> int:
        try:
            with open(self.state_files["book_index"], "r") as f:
                return int(f.read().strip())
        except:
            return self.book_max

    def _save_current_book_number(self, number: int):
        with open(self.state_files["book_index"], "w") as f:
            f.write(str(number))

    def _get_max_book_number(self) -> int:
        return self.book_max

    def get_next_book(self) -> Optional[Dict]:
        self.book_max = self._get_max_book_number()
        current = self._get_current_book_number()

        if current < self.book_max:
            next_number = current + 1
        else:
            next_number = self.book_min

        book_url = f"https://vk.ru/wall-186451829_{next_number}"

        self._save_current_book_number(next_number)
        logger.info(f"Книга {next_number}: {book_url}")

        return {
            "url": book_url,
            "description": "📖 Интересная статья"
        }

    def get_article_slug_from_post(self, post_number: int) -> Optional[str]:
        post_url = f"https://vk.ru/wall-186451829_{post_number}"

        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            response = requests.get(post_url, headers=headers, timeout=15)

            if response.status_code != 200:
                logger.error(f"Не удалось получить пост {post_number}")
                return None

            match = re.search(r'https?://vk\.ru/(@socnep\.biblio-|@-\d+-)[^\s"\'>]+', response.text)
            if not match:
                match = re.search(r'vk\.ru/(@socnep\.biblio-|@-\d+-)[^\s"\'>]+', response.text)

            if match:
                slug = match.group(0)
                if not slug.startswith('http'):
                    slug = 'https://' + slug
                logger.info(f"Пост {post_number} -> {slug}")
                return slug

            logger.warning(f"Не найдена ссылка на статью в посте {post_number}")
            return None

        except Exception as e:
            logger.error(f"Ошибка парсинга поста {post_number}: {e}")
            return None

    # ==================== НОВОЕ: ТЕКСТ ПОСТА ПО ССЫЛКЕ ====================
    def get_post_text(self, post_url: str) -> Optional[str]:
        """Извлекает текст поста VK по ссылке вида https://vk.ru/wall-186451829_123"""
        match = re.search(r'wall(-?\d+_\d+)', post_url)
        if not match:
            logger.error(f"Не удалось извлечь ID поста из {post_url}")
            return None

        post_id = match.group(1)

        try:
            response = requests.get(
                "https://api.vk.com/method/wall.getById",
                params={
                    "posts": post_id,
                    "access_token": self.token,
                    "v": "5.199"
                },
                timeout=15
            )
            data = response.json()
            logger.info(f"VK API raw response для {post_id}: {data}")

            if "error" in data:
                logger.error(f"VK API error: {data['error']}")
                return None

            response_data = data.get("response")

            # VK может вернуть список напрямую, либо объект с items
            if isinstance(response_data, list):
                items = response_data
            elif isinstance(response_data, dict):
                items = response_data.get("items", [])
            else:
                logger.error(f"Неожиданный формат response для {post_id}: {type(response_data)}")
                return None

            if not items:
                logger.warning(f"Пост {post_id} не найден или пуст")
                return None

            text = items[0].get("text", "").strip()
            if not text:
                logger.warning(f"Пост {post_id} не содержит текста")
                return None

            logger.info(f"Получен текст поста {post_id} ({len(text)} символов)")
            return text

        except Exception as e:
            logger.exception(f"Ошибка запроса к VK API для {post_id}: {e}")
            return None

    # ==================== ОСТАЛЬНЫЕ МЕТОДЫ ====================

    def get_video_links_from_playlist(self, playlist_url: str) -> list:
        if playlist_url in self.video_cache:
            logger.info(f"Из кэша: {len(self.video_cache[playlist_url])} видео")
            return self.video_cache[playlist_url]

        try:
            result = subprocess.run(
                ["yt-dlp", "--flat-playlist", "--print", "webpage_url", playlist_url],
                capture_output=True, text=True, timeout=120
            )
            if result.returncode != 0:
                logger.error(f"Ошибка yt-dlp: {result.stderr}")
                return []

            links = [line.strip().replace('vk.com', 'vkvideo.ru') for line in result.stdout.splitlines() if
                     line.strip()]
            self.video_cache[playlist_url] = links
            self._save_video_cache()
            logger.info(f"Найдено {len(links)} видео в плейлисте")
            return links
        except Exception as e:
            logger.error(f"Ошибка: {e}")
            return []

    def get_random_video_from_playlist(self, playlist_name: str) -> Optional[str]:
        playlist_url = self.playlist_urls.get(playlist_name)
        if not playlist_url:
            return None

        links = self.get_video_links_from_playlist(playlist_url)
        if not links:
            return None

        random.shuffle(links)

        for video_url in links:
            if not self.weekly_cache_video.is_used(video_url):
                self.weekly_cache_video.mark_used(video_url)
                return video_url

        logger.warning(f"Все видео из {playlist_name} использованы. Применяем FIFO.")
        oldest_video = self.weekly_cache_video.get_oldest_and_remove()

        if oldest_video:
            self.weekly_cache_video.mark_used(oldest_video)
            return oldest_video

        return random.choice(links)

    def get_video_description(self, video_url: str) -> str:
        try:
            result = subprocess.run(
                ["yt-dlp", "--get-description", video_url],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode != 0:
                return ""
            desc = result.stdout.strip()
            if len(desc) > 800:
                desc = desc[:797] + "..."
            return desc
        except:
            return ""

    async def get_pdf_from_s3(self, prefix: str) -> Optional[Dict]:
        try:
            from pypdf import PdfReader
            import io
        except ImportError:
            logger.error("pypdf не установлен")
            return None

        bucket = self.pdf_buckets.get(prefix)
        if not bucket:
            logger.error(f"Неизвестный префикс: {prefix}")
            return None

        response = self.s3.list_objects_v2(Bucket=bucket, Prefix="")
        if 'Contents' not in response:
            logger.warning(f"Нет файлов в бакете {bucket}")
            return None

        pdf_files = []
        for obj in response['Contents']:
            key = obj['Key']
            if key.lower().endswith('.pdf'):
                pdf_files.append(key)

        if not pdf_files:
            logger.warning(f"Нет PDF в бакете {bucket}")
            return None

        random.shuffle(pdf_files)
        pdf_key = None

        for key in pdf_files:
            if not self.weekly_cache_pdf.is_used(key):
                pdf_key = key
                self.weekly_cache_pdf.mark_used(key)
                break

        if not pdf_key:
            logger.warning(f"Все PDF из {prefix} использованы за неделю. Применяем FIFO.")
            oldest_pdf = self.weekly_cache_pdf.get_oldest_and_remove()

            if oldest_pdf and oldest_pdf in pdf_files:
                pdf_key = oldest_pdf
                self.weekly_cache_pdf.mark_used(pdf_key)
            else:
                pdf_key = random.choice(pdf_files)
                self.weekly_cache_pdf.mark_used(pdf_key)

        logger.info(f"Выбран PDF: {pdf_key}")

        encoded_key = quote(pdf_key, safe='')
        pdf_url = f"https://storage.yandexcloud.net/{bucket}/{encoded_key}"

        description = None

        txt_key = pdf_key.replace('.pdf', '.txt')
        try:
            txt_obj = self.s3.get_object(Bucket=bucket, Key=txt_key)
            description = txt_obj['Body'].read().decode('utf-8').strip()
            logger.info(f"✅ Описание из TXT")
        except:
            logger.debug(f"Нет TXT для {pdf_key}")

        if not description:
            try:
                pdf_obj = self.s3.get_object(Bucket=bucket, Key=pdf_key)
                pdf_bytes = pdf_obj['Body'].read()
                reader = PdfReader(io.BytesIO(pdf_bytes))
                text_parts = []
                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)
                if text_parts:
                    description = '\n'.join(text_parts).strip()
                    logger.info(f"✅ Описание из PDF")
            except Exception as e:
                logger.error(f"Ошибка парсинга PDF: {e}")

        if description:
            paragraphs = re.split(r'\n\s*\n', description, maxsplit=1)
            first_paragraph = paragraphs[0].strip()
            if len(first_paragraph) < 100 and len(description) > 200:
                first_paragraph = description[:500].strip()
            if not first_paragraph.endswith(('.', '!', '?', '…')):
                first_paragraph = first_paragraph.rstrip() + "..."
            description = first_paragraph
            if len(description) > 800:
                description = description[:797] + "..."

            lines = description.split('\n')
            first_line = lines[0].strip() if lines else ""
            if re.match(r'^\d{8}\s*\|', first_line):
                description = '\n'.join(lines[1:]).strip()

        filename = Path(pdf_key).stem.replace('_', ' ').replace('-', ' ')
        if not description:
            description = filename

        return {'url': pdf_url, 'description': description, 'filename': filename}

    def send_to_channel(self, text: str):
        if len(text) > 4093:
            text = text[:4093].rstrip() + "…"
            logger.warning(f"Сообщение обрезано")

        url = f"https://platform-api.max.ru/messages?chat_id={self.channel_id}"
        headers = {"Authorization": f"{self.bot_token}", "Content-Type": "application/json"}

        try:
            response = requests.post(url, headers=headers, json={"text": text}, timeout=30)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as e:
            logger.error(f"Ошибка MAX API: {e.response.status_code}")
            raise

    def publish_video(self, playlist_name: str):
        video_url = self.get_random_video_from_playlist(playlist_name)
        if not video_url:
            logger.error(f"Нет видео для {playlist_name}")
            return

        description = self.get_video_description(video_url)
        prefix = self.video_prefixes.get(playlist_name, "")

        if description:
            message = f"{prefix}\n\n{description}\n\n🎬 Смотреть: {video_url}"
        else:
            message = f"{prefix}\n\n🎬 Смотреть: {video_url}"

        self.send_to_channel(message)
        logger.info(f"Опубликовано видео: {playlist_name}")

    async def publish_pdf(self, pdf_prefix: str):
        pdf_data = await self.get_pdf_from_s3(pdf_prefix)
        if not pdf_data:
            logger.error(f"❌ Нет PDF для {pdf_prefix}, пропускаем")
            return

        prefix = self.pdf_prefixes.get(pdf_prefix, "📄 Материал")

        if pdf_prefix in ["pt", "fa", "zh"]:
            filename = pdf_data.get('filename', 'Материал')
            message = f"{prefix}\n\n{filename}\n\n📄 Читать: {pdf_data['url']}"
        else:
            if pdf_data.get('description'):
                message = f"{prefix}\n\n{pdf_data['description']}\n\n📄 Читать: {pdf_data['url']}"
            else:
                message = f"{prefix}\n\n{pdf_data['filename']}\n\n📄 Читать: {pdf_data['url']}"

        self.send_to_channel(message)
        logger.info(f"✅ Опубликован PDF: {pdf_prefix}")

    def publish_article(self):
        book = self.wall_sync.get_random_post()
        if not book:
            logger.error("Нет доступных постов в кэше для публикации")
            return

        post_text = self.get_post_text(book['url'])

        if post_text:
            message = f"📚 Книга\n\n{post_text}"
        else:
            logger.warning(f"Текст поста не получен, публикуем ссылку: {book['url']}")
            message = f"📚 Книга\n\n📖 Читать: {book['url']}"

        self.send_to_channel(message)
        logger.info(f"✅ Опубликована случайная книга")


# ========== ЗАПУСК ПО РАСПИСАНИЮ ==========

publisher = VkIntegration()


async def publish_video_async(playlist_name: str):
    return publisher.publish_video(playlist_name)


async def publish_pdf_async(pdf_prefix: str):
    return await publisher.publish_pdf(pdf_prefix)


async def publish_article_async():
    return publisher.publish_article()


# === ОБНОВЛЕННОЕ РАСПИСАНИЕ ОТ ЗАКАЗЧИКА ===
schedule_map = {
    9: lambda: publish_video_async(publisher.get_playlist_type3()),
    10: lambda: publish_pdf_async("mod"),
    11: lambda: publish_video_async(publisher.get_playlist_type4()),
    12: lambda: publish_video_async(publisher.get_next_playlist_type1()),
    13: lambda: publish_pdf_async("fa"),
    14: lambda: publish_pdf_async("zh"),
    15: lambda: publish_article_async(),
    16: lambda: publish_video_async(publisher.get_playlist_type5()),
    17: lambda: publish_pdf_async("soc"),
    18: lambda: publish_video_async(publisher.get_next_playlist_type2()),
    19: lambda: publish_pdf_async("pt"),
    20: lambda: publish_video_async(publisher.get_playlist_type6())
}


def run_by_hour(hour: int):
    if hour in schedule_map:
        logger.info(f"🕐 {hour}:00 - Запуск публикации")
        asyncio.run(schedule_map[hour]())
    else:
        logger.debug(f"🕐 {hour}:00 - Нет публикации")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        hour = int(sys.argv[1])
        run_by_hour(hour)