import time
import json
import os
import paho.mqtt.client as mqtt
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup

# --- CONFIGURATION (Falls back to defaults if Unraid variables aren't set) ---
TARGET_MEMBER = os.environ.get("TRADEME_MEMBER_ID", "2878494")
MQTT_BROKER = os.environ.get("MQTT_BROKER_IP", "192.168.1.107")
MQTT_PORT = int(os.environ.get("MQTT_PORT", 1883))
MQTT_TOPIC = os.environ.get("MQTT_TOPIC", "homeassistant/sensor/trademe_seller/state")
SCRAPE_INTERVAL = int(os.environ.get("SCRAPE_INTERVAL", 3600))

def parse_search_card(raw_text, url):
    parts = [p.strip() for p in raw_text.split('|')]
    item_data = {"title": "Unknown", "closes": "Unknown", "url": url}
    if "Closes:" in parts:
        closes_index = parts.index("Closes:") + 1
        if closes_index < len(parts):
            item_data["closes"] = parts[closes_index]
            title_index = closes_index + 1
            if title_index < len(parts):
                item_data["title"] = parts[title_index]
    return item_data

def scrape_deep_details(page, url):
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_selector("tg-listing-detail, tm-auction-detail, .tm-markdown", timeout=5000)
        time.sleep(1.5)
    except Exception:
        pass
    
    soup = BeautifulSoup(page.content(), 'html.parser')
    details = {"bids": "0 Bids", "current_bid": "No bids", "reserve": "Unknown", "watchers": "0"}
    
    page_text = soup.get_text(separator=" | ", strip=True)
    text_parts = [p.strip() for p in page_text.split('|')]
    
    for i, part in enumerate(text_parts):
        if "others watchlisted" in part.lower() or "other watchlisted" in part.lower():
            if i > 0:
                details["watchers"] = text_parts[i - 1]
        if "bids" in part.lower() and (part[0].isdigit() or "no" in part.lower()):
            details["bids"] = part
        if any(kw in part.lower() for kw in ["no reserve", "reserve met", "reserve not met"]):
            details["reserve"] = part
        if "current bid" in part.lower() or "starting price" in part.lower():
            if i + 1 < len(text_parts):
                details["current_bid"] = text_parts[i + 1]
            
    return details

def run_scraper():
    base_url = f"https://www.trademe.co.nz/a/search?member_listing={TARGET_MEMBER}"
    all_listings = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_viewport_size({"width": 1280, "height": 1080})
        
        page_num = 1
        current_url = base_url
        
        while True:
            try:
                page.goto(current_url)
                page.wait_for_selector("tg-search-results, .tm-search-results, tm-marketplace-search-card", timeout=8000)
                time.sleep(2)
            except Exception:
                break
            
            soup = BeautifulSoup(page.content(), 'html.parser')
            cards = soup.find_all('a', href=True)
            page_listings_count = 0
            
            for card in cards:
                href = card['href']
                if '/listing/' in href:
                    card_text = card.get_text(separator=" | ", strip=True)
                    full_url = f"https://www.trademe.co.nz{href}"
                    
                    if not any(listing['url'] == full_url for listing in all_listings):
                        clean_card = parse_search_card(card_text, full_url)
                        all_listings.append(clean_card)
                        page_listings_count += 1
            
            next_button = page.locator("a:has-text('Next')")
            if next_button.is_visible():
                page_num += 1
                current_url = f"https://www.trademe.co.nz/a/search?member_listing={TARGET_MEMBER}&page={page_num}"
            else:
                break
        
        for listing in all_listings:
            deep_data = scrape_deep_details(page, listing['url'])
            listing.update(deep_data)
            time.sleep(1)
            
        browser.close()
        return all_listings

if __name__ == "__main__":
    print("TradeMe Scraper Daemon Initialized.")
    while True:
        print(f"\n--- Starting Scheduled Scrape at {time.strftime('%Y-%m-%d %H:%M:%S')} ---")
        try:
            listings_data = run_scraper()
            
            # Package and Send to MQTT
            client = mqtt.Client()
            client.connect(MQTT_BROKER, MQTT_PORT, 60)
            payload = {
                "total_listings": len(listings_data),
                "listings": listings_data
            }
            client.publish(MQTT_TOPIC, json.dumps(payload), retain=True)
            client.disconnect()
            print(f"Successfully synced {len(listings_data)} items to MQTT broker.")
            
        except Exception as e:
            print(f"An error occurred during execution: {e}")
            
        print(f"Sleeping for {SCRAPE_INTERVAL // 60} minutes...")
        time.sleep(SCRAPE_INTERVAL)