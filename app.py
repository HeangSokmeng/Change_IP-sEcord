#!/usr/bin/env python3
"""
Tor IP Changer

This script provides a simple and reliable way to change the IP address used by Tor.
It attempts multiple methods in a sequence:
1.  Sends a 'SIGNAL NEWNYM' command to the Tor Control Port (using secure cookie authentication).
2.  Restarts the Tor system service.
3.  Manually kills and restarts the Tor process.

The script then verifies the IP change by querying an IP-check service through the Tor SOCKS5 proxy.
"""

import os
import socket
import subprocess
import sys
import time
from typing import Optional

import requests

# --- Configuration ---
TOR_SOCKS_PROXY = 'socks5h://127.0.0.1:9050'
TOR_CONTROL_HOST = '127.0.0.1'
TOR_CONTROL_PORT = 9051
TOR_AUTH_COOKIE_PATH = '/run/tor/control.authcookie'


# --- Helper Functions ---
def get_current_ip() -> Optional[str]:
    """
    Fetches the current public IP address through the Tor SOCKS5 proxy.

    Returns:
        The public IP address as a string, or None if the request fails.
    """
    proxies = {'http': TOR_SOCKS_PROXY, 'https': TOR_SOCKS_PROXY}
    ip_services = [
        'http://checkip.amazonaws.com',
        'http://ipecho.net/plain',
        'http://icanhazip.com',
    ]

    for service in ip_services:
        try:
            response = requests.get(service, proxies=proxies, timeout=10)
            response.raise_for_status()
            return response.text.strip()
        except requests.RequestException:
            continue
    return None


def get_auth_cookie() -> Optional[bytes]:
    """
    Reads the Tor Control Port authentication cookie from its default location.

    Returns:
        The authentication cookie as bytes, or None if the file is not found.
    """
    try:
        with open(TOR_AUTH_COOKIE_PATH, 'rb') as f:
            return f.read()
    except FileNotFoundError:
        return None


# --- IP Change Methods ---
def change_ip_via_control_port() -> bool:
    """
    Method 1: Uses the Tor Control Port to request a new circuit.
    Authenticates using the ControlPort cookie.

    Returns:
        True if the IP change signal was successful, False otherwise.
    """
    try:
        auth_cookie = get_auth_cookie()
        if not auth_cookie:
            print("  ❌ Authentication cookie not found. Method failed.")
            return False

        with socket.create_connection((TOR_CONTROL_HOST, TOR_CONTROL_PORT), timeout=5) as s:
            s.sendall(b'AUTHENTICATE ' + auth_cookie.hex().encode('utf-8') + b'\r\n')
            auth_response = s.recv(1024)
            if b'250 OK' not in auth_response:
                print("  ❌ Authentication failed on Tor Control Port.")
                return False

            s.sendall(b'SIGNAL NEWNYM\r\n')
            signal_response = s.recv(1024)
            return b'250 OK' in signal_response

    except (socket.error, socket.timeout) as e:
        print(f"  ❌ Control Port connection failed: {e}")
    except Exception as e:
        print(f"  ❌ An unexpected error occurred: {e}")
    return False


def restart_tor_service() -> bool:
    """
    Method 2: Restarts the Tor system service using `systemctl`.

    Returns:
        True if the service restart command succeeded, False otherwise.
    """
    try:
        subprocess.run(['sudo', 'systemctl', 'restart', 'tor'], check=True, capture_output=True)
        time.sleep(3)  # Wait for the service to restart
        return True
    except subprocess.CalledProcessError as e:
        print(f"  ❌ Failed to restart tor service: {e.stderr.decode().strip()}")
        return False


def kill_and_restart_tor() -> bool:
    """
    Method 3: Manually kills the Tor process and restarts it.

    Returns:
        True if the kill and restart commands succeeded, False otherwise.
    """
    try:
        subprocess.run(['sudo', 'pkill', 'tor'], check=True)
        time.sleep(2)
        subprocess.run(['sudo', 'tor', '--runasdaemon', '1'], check=True)
        time.sleep(3)  # Wait for the new process to establish
        return True
    except subprocess.CalledProcessError as e:
        print(f"  ❌ Failed to kill/restart tor process: {e.stderr.decode().strip()}")
        return False


# --- Main Execution ---
def main() -> None:
    """
    Main function to run the Tor IP change process.
    """
    print("=== Tor IP Changer ===")

    initial_ip = get_current_ip()
    if initial_ip is None:
        print("❌ Could not connect through Tor proxy. Is Tor running?")
        sys.exit(1)

    print(f"🌐 Initial IP: {initial_ip}")

    try:
        num_changes = int(input("Number of changes (0 for infinite): "))
        interval = int(input("Seconds between changes: "))
    except ValueError:
        print("❌ Invalid input. Please enter numbers only.")
        sys.exit(1)

    change_methods = [
        change_ip_via_control_port,
        restart_tor_service,
        kill_and_restart_tor
    ]

    attempts, successes = 0, 0
    current_ip = initial_ip

    try:
        while num_changes == 0 or attempts < num_changes:
            print(f"\n🔄 Attempt {attempts + 1}...")
            ip_changed = False

            for method_func in change_methods:
                if method_func():
                    print("  Awaiting new Tor circuit...")
                    time.sleep(5)
                    new_ip = get_current_ip()

                    if new_ip and new_ip != current_ip:
                        print(f"✅ Success! {current_ip} -> {new_ip}")
                        current_ip = new_ip
                        successes += 1
                        ip_changed = True
                        break
                    else:
                        print("  Method succeeded, but IP did not change. Trying next method.")
                else:
                    print("  Method failed. Trying next method.")

            if not ip_changed:
                print("❌ All methods failed to change IP.")
            
            attempts += 1
            if num_changes == 0 or attempts < num_changes:
                print(f"⏳ Waiting for {interval} seconds...")
                time.sleep(interval)

    except KeyboardInterrupt:
        print("\n🛑 Process interrupted by user.")
    
    print("\n--- Statistics ---")
    print(f"Total attempts: {attempts}")
    print(f"Successful changes: {successes}")
    success_rate = (successes / attempts * 100) if attempts else 0
    print(f"Success rate: {success_rate:.1f}%")


if __name__ == '__main__':
    main()